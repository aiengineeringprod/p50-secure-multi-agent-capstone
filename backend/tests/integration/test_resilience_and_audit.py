"""Timeout, bounded retry, unknown outcome, run deadline, and audit tamper evidence."""

from sqlalchemy import text

from tests.support import headers

TENANT = "learning-lab"


async def test_transient_read_failures_are_retried_within_the_bound_then_reported(client):
    body = {
        "task": "Summarize the refund policy",
        "purpose": "Retry bound check",
        "fault": "read_transient",
        "max_retries": 2,
    }
    run = (await client.post("/v1/runs", json=body, headers=headers("operator"))).json()
    assert run["status"] == "failed" and run["error_code"] == "DEPENDENCY_UNAVAILABLE"
    retrieval = next(t for t in run["tool_calls"] if t["tool"] == "kb_search")
    assert retrieval["attempts"] == 3  # one attempt plus two bounded retries
    assert retrieval["status"] == "failed"


async def test_write_timeout_is_an_unknown_outcome_that_needs_reconciliation(client, app):
    body = {
        "task": "Summarize the refund policy and open a ticket",
        "purpose": "Unknown outcome check",
        "fault": "write_timeout",
    }
    run = (await client.post("/v1/runs", json=body, headers=headers("operator"))).json()
    ticket = next(t for t in run["tool_calls"] if t["tool"] == "ticket_create")
    assert ticket["status"] == "unknown_outcome"
    assert ticket["error"]["code"] == "UNKNOWN_REMOTE_OUTCOME" and ticket["attempts"] == 1
    assert run["status"] == "needs_reconciliation"
    async with app.state.owner_sessions() as session:
        committed = (
            await session.execute(
                text("SELECT count(*) FROM tickets WHERE run_id = CAST(:r AS uuid)"), {"r": run["id"]}
            )
        ).scalar()
    assert committed == 1  # the write committed before the confirmation timed out


async def test_run_deadline_marks_the_run_timed_out(client, app, monkeypatch):
    import asyncio

    from app import services

    async def slow(deps, task):
        await asyncio.sleep(5)
        return {}

    monkeypatch.setattr(services, "run_graph", slow)
    body = {"task": "Summarize the refund policy", "purpose": "Deadline check", "deadline_seconds": 0.5}
    run = (await client.post("/v1/runs", json=body, headers=headers("operator"))).json()
    assert run["status"] == "timed_out" and run["error_code"] == "RUN_DEADLINE"


async def test_tampering_with_the_audit_log_is_detected_and_restorable(client, app):
    platform = app.state.platform
    audit = platform.audit
    assert (await audit.verify(TENANT))["valid"] is True
    async with app.state.owner_sessions() as session, session.begin():
        seq, original = (
            await session.execute(
                text("SELECT seq, payload_json FROM audit_events WHERE tenant_id = :t ORDER BY seq LIMIT 1"),
                {"t": TENANT},
            )
        ).one()
        await session.execute(
            text("UPDATE audit_events SET payload_json = :p WHERE seq = :s"),
            {"p": original.replace("run.created", "run.edited"), "s": seq},
        )
    broken = await audit.verify(TENANT)
    assert broken["valid"] is False and broken["first_broken_seq"] == seq
    async with app.state.owner_sessions() as session, session.begin():
        await session.execute(
            text("UPDATE audit_events SET payload_json = :p WHERE seq = :s"), {"p": original, "s": seq}
        )
    assert (await audit.verify(TENANT))["valid"] is True
