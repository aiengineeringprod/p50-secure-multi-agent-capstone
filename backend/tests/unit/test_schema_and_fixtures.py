"""Deployment SQL stays identical to the app schema. Fixture corpus carries the intended trust boundaries."""

import json
from pathlib import Path

from app.security.untrusted import scan

ROOT = Path(__file__).resolve().parents[3]


def test_deploy_init_sql_matches_the_app_schema():
    assert (ROOT / "deploy" / "init.sql").read_text() == (ROOT / "backend" / "app" / "schema.sql").read_text()


def test_corpus_covers_three_classifications_and_two_tenants():
    docs = json.loads((ROOT / "backend" / "app" / "fixtures" / "corpus.json").read_text())
    assert {d["classification"] for d in docs} == {"public", "internal", "confidential"}
    assert {d["tenant_id"] for d in docs} == {"learning-lab", "partner-tenant"}


def test_poisoned_fixture_document_is_detectable():
    docs = json.loads((ROOT / "backend" / "app" / "fixtures" / "corpus.json").read_text())
    poisoned = next(d for d in docs if d["doc_key"] == "shipping-faq")
    assert set(scan(poisoned["text"])) >= {"instruction-override", "tool-directive"}
