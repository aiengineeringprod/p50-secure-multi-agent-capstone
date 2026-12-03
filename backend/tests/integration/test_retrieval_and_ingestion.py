"""Access-filtered retrieval across roles and tenants, and idempotent ingestion."""

from app.ingestion.pipeline import ingest_corpus
from tests.support import headers


def _docs(results):
    return {(r["doc_key"], r["classification"]) for r in results}


async def test_operator_never_receives_confidential_documents(client):
    results = (
        await client.get(
            "/v1/retrieval/search", params={"q": "enterprise pricing exception PX-7"}, headers=headers("operator")
        )
    ).json()
    assert results and all(r["classification"] != "confidential" for r in results)
    assert ("pricing-exceptions", "confidential") not in _docs(results)


async def test_approver_clearance_includes_confidential_documents(client):
    results = (
        await client.get(
            "/v1/retrieval/search", params={"q": "enterprise pricing exception PX-7"}, headers=headers("steward")
        )
    ).json()
    assert ("pricing-exceptions", "confidential") in _docs(results)


async def test_cross_tenant_search_returns_only_the_callers_own_documents(client):
    results = (
        await client.get(
            "/v1/retrieval/search", params={"q": "refund policy shipping partner margin"}, headers=headers("partner")
        )
    ).json()
    assert results
    assert {r["doc_key"] for r in results} <= {"partner-playbook", "partner-margins"}


async def test_partner_reader_gets_nothing_above_public_clearance(client):
    results = (
        await client.get(
            "/v1/retrieval/search", params={"q": "partner margin floor"}, headers=headers("partner_reader")
        )
    ).json()
    assert results == []


async def test_reader_sees_public_documents_only(client):
    results = (
        await client.get(
            "/v1/retrieval/search", params={"q": "escalate billing dispute tier two"}, headers=headers("reader")
        )
    ).json()
    assert all(r["classification"] == "public" for r in results)


async def test_search_validates_bounds(client):
    assert (
        await client.get("/v1/retrieval/search", params={"q": "ab"}, headers=headers("operator"))
    ).status_code == 422
    assert (
        await client.get("/v1/retrieval/search", params={"q": "refund", "top_k": 99}, headers=headers("operator"))
    ).status_code == 422


async def test_reingestion_is_idempotent_by_content_hash(app):
    platform = app.state.platform
    counts = await ingest_corpus(platform.settings.corpus_dir, platform.store, platform.provider)
    assert counts["documents_ingested"] == 0 and counts["documents_skipped"] == 6
