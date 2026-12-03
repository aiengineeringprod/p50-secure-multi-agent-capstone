"""Approval state rules, argument digest binding, payload bounds and rate limiting."""

from datetime import UTC, datetime, timedelta

import pytest

from app.security.approval import ApprovalError, arguments_digest, check_decider, transition, verify_digest
from app.security.authn import Principal
from app.security.payload import check_payload
from app.security.rate_limit import TokenBucketLimiter

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def _approval(**overrides):
    base = {
        "tenant_id": "learning-lab",
        "requested_by": "operator-1",
        "status": "pending",
        "expires_at": NOW + timedelta(hours=1),
    }
    return {**base, **overrides}


APPROVER = Principal("learning-lab", "steward-1", "approver")


def test_a_different_approver_in_the_same_tenant_may_decide():
    check_decider(_approval(), APPROVER, NOW)


def test_other_tenant_sees_not_found_not_forbidden():
    with pytest.raises(ApprovalError) as err:
        check_decider(_approval(), Principal("partner-tenant", "x", "approver"), NOW)
    assert (err.value.status, err.value.code) == (404, "NOT_FOUND")


def test_operator_cannot_decide():
    with pytest.raises(ApprovalError) as err:
        check_decider(_approval(), Principal("learning-lab", "x", "operator"), NOW)
    assert err.value.code == "ROLE_NOT_PERMITTED"


def test_requester_cannot_approve_their_own_action():
    with pytest.raises(ApprovalError) as err:
        check_decider(_approval(requested_by="steward-1"), APPROVER, NOW)
    assert err.value.code == "SELF_APPROVAL_FORBIDDEN"


def test_expired_approval_cannot_be_decided_one_second_after_expiry():
    with pytest.raises(ApprovalError) as err:
        check_decider(_approval(expires_at=NOW - timedelta(seconds=1)), APPROVER, NOW)
    assert err.value.code == "APPROVAL_EXPIRED"


def test_boundary_at_exact_expiry_counts_as_expired():
    with pytest.raises(ApprovalError):
        check_decider(_approval(expires_at=NOW), APPROVER, NOW)


def test_second_decision_on_a_settled_approval_is_refused():
    with pytest.raises(ApprovalError) as err:
        check_decider(_approval(status="approved"), APPROVER, NOW)
    assert err.value.code == "APPROVAL_NOT_PENDING"


def test_state_machine_allows_only_listed_transitions():
    assert transition("pending", "approved") == "approved"
    assert transition("approved", "executed") == "executed"
    with pytest.raises(ApprovalError):
        transition("denied", "approved")
    with pytest.raises(ApprovalError):
        transition("pending", "executed")


def test_digest_binds_the_exact_arguments_and_ignores_key_order():
    args = {"to": "ada@acme.example", "subject": "s", "body": "b"}
    digest = arguments_digest(args)
    assert verify_digest({"body": "b", "subject": "s", "to": "ada@acme.example"}, digest)
    assert not verify_digest({**args, "body": "changed"}, digest)


def test_payload_size_boundary():
    assert check_payload({"q": "x" * 10}, max_bytes=4096, max_depth=6) is None
    assert check_payload({"q": "x" * 5000}, max_bytes=4096, max_depth=6) == "PAYLOAD_TOO_LARGE"


def test_payload_depth_boundary():
    nested = {"a": {"b": {"c": {"d": {"e": {"f": {"g": 1}}}}}}}
    assert check_payload(nested, max_bytes=4096, max_depth=8) is None
    assert check_payload(nested, max_bytes=4096, max_depth=4) == "PAYLOAD_TOO_DEEP"


def test_rate_limiter_denies_when_bucket_is_empty_and_refills_over_time():
    clock = {"now": 0.0}
    limiter = TokenBucketLimiter(capacity=2, refill_per_second=1, clock=lambda: clock["now"])
    assert [limiter.allow("k") for _ in range(3)] == [True, True, False]
    clock["now"] = 1.0
    assert limiter.allow("k") is True
    assert limiter.allow("other") is True  # separate bucket per key
