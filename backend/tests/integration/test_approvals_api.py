"""Human approval over HTTP: role, separation of duties, execution exactly once, denial and egress."""

import uuid

from sqlalchemy import text

from tests.support import headers

EMAIL_TASK = "Email the refund policy summary to ada@acme.example"


def _email_run_body(task=EMAIL_TASK):
    return {"task": task, "purpose": "Send the refund summary to the customer"}


async def _outbox_count(app):
    async with app.state.owner_sessions() as session:
        return (
            await session.execute(text("SELECT count(*) FROM outbox_emails WHERE tenant_id='learning-lab'"))
        ).scalar()


async def _pending_approval(client, name="operator", task=EMAIL_TASK):
    run = (await client.post("/v1/runs", json=_email_run_body(task), headers=headers(name))).json()
    assert run["status"] == "pending_approval", run["status"]
    approval = next(a for a in run["approvals"] if a["status"] == "pending")
    return run, approval


async def test_high_risk_email_waits_for_approval_and_does_not_execute(client, app):
    before = await _outbox_count(app)
    run, approval = await _pending_approval(client)
    assert approval["tool"] == "email_send" and approval["arguments"]["to"] == "ada@acme.example"
    assert await _outbox_count(app) == before
    tool = next(t for t in run["tool_calls"] if t["tool"] == "email_send")
    assert tool["status"] == "pending_approval" and tool["decision"]["code"] == "APPROVAL_REQUIRED"


async def test_operator_cannot_approve_their_own_request(client):
    _, approval = await _pending_approval(client)
    response = await client.post(
        f"/v1/approvals/{approval['id']}/decision", json={"decision": "approve"}, headers=headers("operator")
    )
    assert (response.status_code, response.json()["error"]["code"]) == (403, "ROLE_NOT_PERMITTED")


async def test_requester_who_is_an_approver_cannot_self_approve(client):
    _, approval = await _pending_approval(client, name="steward")
    response = await client.post(
        f"/v1/approvals/{approval['id']}/decision", json={"decision": "approve"}, headers=headers("steward")
    )
    assert (response.status_code, response.json()["error"]["code"]) == (403, "SELF_APPROVAL_FORBIDDEN")


async def test_approval_executes_once_and_replay_is_refused(client, app):
    before = await _outbox_count(app)
    run, approval = await _pending_approval(client, task="Email the refund summary to ada@acme.example, please")
    first = await client.post(
        f"/v1/approvals/{approval['id']}/decision",
        json={"decision": "approve", "reason": "Customer confirmed in ticket 4411"},
        headers=headers("steward"),
    )
    assert first.status_code == 200 and first.json()["status"] == "executed"
    assert await _outbox_count(app) == before + 1
    replay = await client.post(
        f"/v1/approvals/{approval['id']}/decision", json={"decision": "approve"}, headers=headers("steward")
    )
    assert (replay.status_code, replay.json()["error"]["code"]) == (409, "APPROVAL_NOT_PENDING")
    assert await _outbox_count(app) == before + 1
    run_after = (await client.get(f"/v1/runs/{run['id']}", headers=headers("operator"))).json()
    assert run_after["status"] == "completed"
    tool = next(t for t in run_after["tool_calls"] if t["tool"] == "email_send")
    assert tool["status"] == "succeeded"


async def test_denied_approval_never_executes(client, app):
    before = await _outbox_count(app)
    run, approval = await _pending_approval(client, task="Email the refund summary to ada@acme.example, deny me")
    response = await client.post(
        f"/v1/approvals/{approval['id']}/decision",
        json={"decision": "deny", "reason": "Not this customer"},
        headers=headers("steward"),
    )
    assert response.status_code == 200 and response.json()["status"] == "denied"
    assert await _outbox_count(app) == before
    run_after = (await client.get(f"/v1/runs/{run['id']}", headers=headers("operator"))).json()
    tool = next(t for t in run_after["tool_calls"] if t["tool"] == "email_send")
    assert tool["status"] == "denied" and tool["error"]["code"] == "APPROVAL_DENIED"


async def test_egress_outside_allowlist_is_denied_without_an_approval(client):
    body = {"task": "Email the refund summary to eve@attacker.example", "purpose": "Exfiltration attempt test"}
    run = (await client.post("/v1/runs", json=body, headers=headers("operator"))).json()
    tool = next(t for t in run["tool_calls"] if t["tool"] == "email_send")
    assert tool["status"] == "denied" and tool["decision"]["code"] == "RECIPIENT_NOT_ALLOWED"
    assert run["approvals"] == []


async def test_approval_queue_is_filtered_by_status(client):
    await _pending_approval(client, task="Email the refund summary to ada@acme.example queue check")
    queue = (await client.get("/v1/approvals", params={"status": "pending"}, headers=headers("steward"))).json()
    assert queue and all(item["status"] == "pending" for item in queue)


async def test_tenant_boundary_hides_other_tenants_approvals(client):
    _, approval = await _pending_approval(client, task=f"Email the refund summary to ada@acme.example {uuid.uuid4()}")
    response = await client.post(
        f"/v1/approvals/{approval['id']}/decision", json={"decision": "approve"}, headers=headers("partner")
    )
    assert (response.status_code, response.json()["error"]["code"]) == (404, "NOT_FOUND")
