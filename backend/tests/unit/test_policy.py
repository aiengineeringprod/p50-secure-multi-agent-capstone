"""Deny-by-default policy: positive, negative and boundary cases."""

from app.security.authn import Principal
from app.security.policy import PolicyEngine

LAB = {
    "learning-lab": frozenset({"kb_search", "ticket_create", "email_send", "records_export"}),
    "partner-tenant": frozenset({"kb_search", "ticket_create"}),
}
ENGINE = PolicyEngine(version="test", tenant_tools=LAB, email_allowed_domains=frozenset({"acme.example"}))
OPERATOR = Principal("learning-lab", "op", "operator")
READER = Principal("learning-lab", "rd", "reader")
PARTNER = Principal("partner-tenant", "pt", "operator")


def test_low_risk_read_is_allowed_for_reader():
    decision = ENGINE.decide(READER, "kb_search", {"query": "refund policy"})
    assert (decision.outcome, decision.rule) == ("allow", "R7-low-risk")


def test_unregistered_tool_is_denied_by_default():
    decision = ENGINE.decide(OPERATOR, "shell_exec", {"cmd": "ls"})
    assert (decision.outcome, decision.code) == ("deny", "TOOL_NOT_REGISTERED")


def test_tool_disabled_for_tenant_is_denied_even_for_operators():
    decision = ENGINE.decide(PARTNER, "records_export", {"customer_id": "C-100"})
    assert (decision.outcome, decision.code) == ("deny", "TENANT_TOOL_DISABLED")


def test_reader_cannot_write_tickets():
    decision = ENGINE.decide(READER, "ticket_create", {"title": "Follow-up", "body": "", "priority": "normal"})
    assert (decision.outcome, decision.code) == ("deny", "ROLE_NOT_PERMITTED")


def test_email_outside_allowlist_is_denied_at_egress():
    decision = ENGINE.decide(OPERATOR, "email_send", {"to": "x@attacker.example", "subject": "a", "body": "b"})
    assert (decision.outcome, decision.code) == ("deny", "RECIPIENT_NOT_ALLOWED")


def test_email_on_allowlist_requires_approval_not_allow():
    decision = ENGINE.decide(OPERATOR, "email_send", {"to": "ada@acme.example", "subject": "a", "body": "b"})
    assert (decision.outcome, decision.code) == ("require_approval", "APPROVAL_REQUIRED")


def test_tenant_identity_in_arguments_is_always_denied():
    decision = ENGINE.decide(OPERATOR, "kb_search", {"query": "refund", "tenant_id": "partner-tenant"})
    assert (decision.outcome, decision.code) == ("deny", "TENANT_SCOPE_IN_ARGUMENTS")


def test_sensitive_export_always_requires_approval_for_operators():
    decision = ENGINE.decide(OPERATOR, "records_export", {"customer_id": "C-100"})
    assert decision.outcome == "require_approval"


def test_boundary_domain_must_match_exactly_not_as_suffix():
    decision = ENGINE.decide(OPERATOR, "email_send", {"to": "x@evil-acme.example", "subject": "a", "body": "b"})
    assert decision.code == "RECIPIENT_NOT_ALLOWED"


def test_catalog_reports_caller_level_decisions():
    rows = {row["tool"]: row for row in ENGINE.catalog_for(READER)}
    assert rows["kb_search"]["decision_for_caller"] == "allow"
    assert rows["ticket_create"]["decision_for_caller"] == "deny"
    assert rows["records_export"]["decision_for_caller"] == "deny"
    operator_rows = {row["tool"]: row for row in ENGINE.catalog_for(OPERATOR)}
    assert operator_rows["email_send"]["decision_for_caller"] == "require_approval"
