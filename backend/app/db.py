"""Async SQLAlchemy engine, schema bootstrap, and the one tenant-scoping helper.

Row-level security (schema.sql) lets the application role see only rows whose tenant_id equals the
transaction-local setting app.tenant_id. tenant_session() is the only place that sets that setting, so every
application query must go through it. The owner role (used for schema DDL only) bypasses nothing because RLS is
FORCEd on every tenant-scoped table.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
APP_ROLE = "p50_app"
TENANT_SETTING = "app.tenant_id"


def make_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(database_url, pool_size=5, max_overflow=5, pool_pre_ping=True)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def tenant_session(sessions: async_sessionmaker, tenant_id: str) -> AsyncIterator[AsyncSession]:
    """One transaction whose RLS scope is tenant_id. set_config(..., true) is transaction-local, so the setting
    cannot leak to the next request that reuses the pooled connection."""
    if not tenant_id:
        raise ValueError("tenant_id is required for tenant-scoped database access")
    async with sessions() as session, session.begin():
        await session.execute(
            text("SELECT set_config(:name, :tenant, true)"), {"name": TENANT_SETTING, "tenant": tenant_id}
        )
        yield session


def split_statements(sql: str) -> list[str]:
    """Split schema SQL on semicolons that end a line, keeping $$-quoted bodies (DO blocks) intact."""
    statements: list[str] = []
    current: list[str] = []
    in_dollar_quote = False
    for line in sql.splitlines():
        stripped = line.strip()
        if not in_dollar_quote and (not stripped or stripped.startswith("--")):
            continue
        current.append(line)
        in_dollar_quote ^= line.count("$$") % 2 == 1
        if not in_dollar_quote and stripped.endswith(";"):
            statements.append("\n".join(current).rstrip().removesuffix(";"))
            current = []
    if "\n".join(current).strip():
        statements.append("\n".join(current))
    return statements


async def apply_schema(engine: AsyncEngine) -> None:
    """Run as the owner role. Idempotent: CREATE ... IF NOT EXISTS, DROP POLICY IF EXISTS before each policy."""
    async with engine.begin() as connection:
        for statement in split_statements(SCHEMA_PATH.read_text()):
            await connection.execute(text(statement))


async def set_app_role_login(engine: AsyncEngine, password: str) -> None:
    """Make the NOLOGIN application role connectable. Runs as the owner. The statement is built server-side with
    format(%I, %L), so the password is quoted by PostgreSQL rather than interpolated by Python."""
    async with engine.begin() as connection:
        statement = (
            await connection.execute(
                text("SELECT format('ALTER ROLE %I LOGIN PASSWORD %L', CAST(:role AS text), CAST(:pw AS text))"),
                {"role": APP_ROLE, "pw": password},
            )
        ).scalar()
        await connection.exec_driver_sql(statement)


async def ping(engine: AsyncEngine) -> bool:
    async with engine.connect() as connection:
        return (await connection.execute(text("SELECT 1"))).scalar() == 1
