"""Run lifecycle over HTTP: auth, roles, contract, idempotency, evidence and visibility."""

import uuid

from tests.support import headers

TASK = "Summarize the refund policy and open a ticket to track it."
PURPOSE = "Answer a refund question for a support agent"


def _body(task=TASK, **extra):
    return {"task": task, "purpose": PURPOSE, **extra}


async def test_operator_run_completes_with_grounded_draft_and_low_risk_ticket(client):
    response = await client.post("/v1/runs", json=_body(), headers=headers("operator"))
    assert response.status_code == 201
    run = response.json()
    assert run["status"] == "completed"
    assert "[refund-policy]" in run["draft"]
    assert run["review"]["verdict"] == "approve"
    tools = {t["tool"]: t for t in run["tool_calls"]}
    assert tools["kb_search"]["status"] == "succeeded"
    assert tools["ticket_create"]["status"] == "succeeded"
    assert tools["ticket_create"]["decision"]["outcome"] == "allow"
    assert all(hit["classification"] in {"public", "internal"} for hit in run["retrieval"])


async def test_identity_comes_from_the_credential_never_from_the_body(client):
    response = await client.post("/v1/runs", json=_body(tenant_id="partner-tenant"), headers=headers("operator"))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"
    assert "partner-tenant" not in response.text
    assert response.json()["request_id"]


async def test_missing_or_unknown_key_is_rejected_with_error_envelope(client):
    missing = await client.get("/v1/session")
    unknown = await client.get("/v1/session", headers={"X-API-Key": "not-a-real-key-000000"})
    for response in (missing, unknown):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


async def test_reader_cannot_submit_runs(client):
    response = await client.post("/v1/runs", json=_body(), headers=headers("reader"))
    assert (response.status_code, response.json()["error"]["code"]) == (403, "ROLE_NOT_PERMITTED")


async def test_idempotency_key_replays_the_same_run_and_refuses_a_different_body(client):
    key = f"idem-{uuid.uuid4()}"
    first = await client.post("/v1/runs", json=_body(), headers={**headers("operator"), "Idempotency-Key": key})
    again = await client.post("/v1/runs", json=_body(), headers={**headers("operator"), "Idempotency-Key": key})
    other = await client.post(
        "/v1/runs",
        json=_body("Different question about shipping times."),
        headers={**headers("operator"), "Idempotency-Key": key},
    )
    assert first.status_code == 201 and again.status_code == 200
    assert first.json()["id"] == again.json()["id"]
    assert other.status_code == 409
    assert other.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_trace_and_audit_are_queryable_and_chain_verifies(client):
    run = (await client.post("/v1/runs", json=_body(), headers=headers("operator"))).json()
    spans = (await client.get(f"/v1/runs/{run['id']}/trace", headers=headers("operator"))).json()
    names = {s["name"] for s in spans}
    assert {
        "agent.supervisor",
        "agent.retrieval",
        "agent.planning",
        "agent.writing",
        "agent.reviewer",
        "gateway.policy",
        "gateway.execute",
        "gateway.audit.complete",
    } <= names
    events = (await client.get(f"/v1/runs/{run['id']}/audit", headers=headers("operator"))).json()
    types = [e["event_type"] for e in events]
    assert types[0] == "run.created" and types[-1] == "run.completed"
    assert "tool_call.completed" in types
    verify = (await client.get("/v1/audit/verify", headers=headers("steward"))).json()
    assert verify["valid"] is True and verify["events"] > 0


async def test_reader_sees_only_their_own_runs(client):
    run = (await client.post("/v1/runs", json=_body(), headers=headers("operator"))).json()
    hidden = await client.get(f"/v1/runs/{run['id']}", headers=headers("reader"))
    assert hidden.status_code == 404
    listing = (await client.get("/v1/runs", headers=headers("reader"))).json()
    assert all(item["caller_id"] == "reader-1" for item in listing)


async def test_unknown_module_is_not_in_the_code_allowlist(client):
    assert (await client.get("/v1/code/config", headers=headers("reader"))).status_code == 404
    source = (await client.get("/v1/code/gateway", headers=headers("reader"))).json()
    assert "class Gateway" in source["source"] and ".env" not in source["path"]


async def test_session_and_catalogue_reflect_the_callers_clearance(client):
    session = (await client.get("/v1/session", headers=headers("reader"))).json()
    assert session["clearance"] == ["public"] and session["tenant_id"] == "learning-lab"
    catalog = {t["tool"]: t for t in (await client.get("/v1/catalog", headers=headers("reader"))).json()["tools"]}
    assert catalog["ticket_create"]["decision_for_caller"] == "deny"


async def test_health_ready_and_metrics_are_served(client):
    ready = await client.get("/health/ready")
    assert ready.status_code == 200 and ready.json()["database"] is True
    metrics = await client.get("/metrics")
    assert metrics.status_code == 200 and "p50_runs_total" in metrics.text
