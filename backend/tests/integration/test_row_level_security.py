"""PostgreSQL row-level security as a second layer behind the repository filters.

These tests connect as the non-superuser application role (p50_app) and deliberately drop the application-level
tenant predicate. The database must still return only the current tenant's rows, and no rows without a tenant.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db import tenant_session
from tests.support import TEST_APP_DATABASE_URL

LAB = "learning-lab"
PARTNER = "partner-tenant"
TENANT_TABLES = (
    "documents",
    "chunks",
    "customers",
    "runs",
    "tool_calls",
    "approvals",
    "trace_spans",
    "audit_events",
    "outbox_emails",
    "tickets",
)


@pytest.fixture
def app_sessions(app):
    return app.state.platform.store.sessions


async def _owner_count(app, table: str, tenant: str) -> int:
    async with app.state.owner_sessions() as session:
        return (
            await session.execute(text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t"), {"t": tenant})
        ).scalar()


async def _seed_customers(app) -> None:
    async with app.state.owner_sessions() as session, session.begin():
        await session.execute(
            text(
                "INSERT INTO customers (tenant_id, customer_id, name, email, plan) VALUES "
                "(:lab, 'rls-lab-1', 'RLS Lab', 'rls-lab@acme.example', 'pro'), "
                "(:partner, 'rls-partner-1', 'RLS Partner', 'rls-partner@partner.example', 'basic') "
                "ON CONFLICT DO NOTHING"
            ),
            {"lab": LAB, "partner": PARTNER},
        )


async def test_application_role_is_not_a_superuser_and_cannot_bypass_rls(app_sessions):
    async with app_sessions() as session:
        role, superuser, bypass = (
            await session.execute(
                text("SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
            )
        ).one()
    assert role == "p50_app"
    assert superuser is False and bypass is False


async def test_every_tenant_scoped_table_has_forced_rls_and_a_tenant_policy(app):
    async with app.state.owner_sessions() as session:
        rows = (
            await session.execute(
                text(
                    "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity, "
                    "EXISTS (SELECT 1 FROM pg_policies p WHERE p.tablename = c.relname "
                    "AND p.policyname = 'tenant_isolation') AS has_policy "
                    "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname = ANY(:tables)"
                ),
                {"tables": list(TENANT_TABLES)},
            )
        ).all()
        tenant_columns = {
            r[0]
            for r in (
                await session.execute(
                    text(
                        "SELECT table_name FROM information_schema.columns "
                        "WHERE table_schema = 'public' AND column_name = 'tenant_id'"
                    )
                )
            ).all()
        }
    assert {r[0] for r in rows} == set(TENANT_TABLES) == tenant_columns
    assert all(enabled and forced and has_policy for _, enabled, forced, has_policy in rows)


async def test_removing_the_application_tenant_filter_still_returns_only_the_current_tenant(app, app_sessions):
    await _seed_customers(app)
    async with tenant_session(app_sessions, LAB) as session:
        customers = (await session.execute(text("SELECT tenant_id, customer_id FROM customers"))).all()
        joined = (
            await session.execute(text("SELECT d.tenant_id FROM chunks c JOIN documents d ON d.id = c.document_id"))
        ).all()
    assert customers and all(tenant == LAB for tenant, _ in customers)
    assert ("rls-lab-1" in {cid for _, cid in customers}) and ("rls-partner-1" not in {cid for _, cid in customers})
    assert all(tenant == LAB for (tenant,) in joined)
    assert await _owner_count(app, "customers", PARTNER) >= 1  # the partner rows exist; RLS hides them


async def test_every_tenant_table_is_scoped_without_any_where_clause(app, app_sessions):
    await _seed_customers(app)
    for table in TENANT_TABLES:
        async with tenant_session(app_sessions, LAB) as session:
            visible = (await session.execute(text(f"SELECT count(*) FROM {table}"))).scalar()
            foreign = (
                await session.execute(text(f"SELECT count(*) FROM {table} WHERE tenant_id <> :t"), {"t": LAB})
            ).scalar()
        assert foreign == 0, table
        assert visible == await _owner_count(app, table, LAB), table


async def test_missing_tenant_setting_returns_no_rows(app, app_sessions):
    await _seed_customers(app)
    assert await _owner_count(app, "customers", LAB) >= 1
    for table in TENANT_TABLES:
        async with app_sessions() as session, session.begin():  # no set_config at all
            assert (await session.execute(text(f"SELECT count(*) FROM {table}"))).scalar() == 0, table
    async with app_sessions() as session, session.begin():
        await session.execute(text("SELECT set_config('app.tenant_id', '', true)"))
        assert (await session.execute(text("SELECT count(*) FROM customers"))).scalar() == 0


async def test_tenant_helper_refuses_an_empty_tenant(app_sessions):
    with pytest.raises(ValueError):
        async with tenant_session(app_sessions, ""):
            pass


async def test_tenant_setting_does_not_leak_to_the_next_transaction_on_the_same_connection(app):
    engine = create_async_engine(TEST_APP_DATABASE_URL, pool_size=1, max_overflow=0)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with tenant_session(sessions, LAB) as session:
            assert (await session.execute(text("SELECT count(*) FROM customers"))).scalar() >= 0
        async with sessions() as session, session.begin():  # same single pooled connection
            assert (await session.execute(text("SELECT count(*) FROM customers"))).scalar() == 0
    finally:
        await engine.dispose()


async def test_cross_tenant_insert_is_rejected_by_the_policy(app, app_sessions):
    with pytest.raises(DBAPIError, match="row-level security"):
        async with tenant_session(app_sessions, LAB) as session:
            await session.execute(
                text(
                    "INSERT INTO customers (tenant_id, customer_id, name, email, plan) "
                    "VALUES (:t, 'rls-forged', 'Forged', 'forged@partner.example', 'basic')"
                ),
                {"t": PARTNER},
            )


async def test_application_role_cannot_rewrite_the_audit_log(app, app_sessions):
    with pytest.raises(DBAPIError, match="permission denied"):
        async with tenant_session(app_sessions, LAB) as session:
            await session.execute(text("UPDATE audit_events SET payload_json = payload_json"))


async def test_each_tenant_audit_chain_verifies_on_its_own(app):
    audit = app.state.platform.audit
    assert (await audit.verify(LAB))["valid"] is True
    assert (await audit.verify(PARTNER))["valid"] is True
