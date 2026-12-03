"""Human approval gate. A high-risk call becomes a pending approval bound to its exact argument digest.

State machine:  pending -> approved -> executed
                pending -> denied
                pending -> expired   (checked on every decision attempt, never executed later)
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from .authn import ROLE_RANK, Principal

ALLOWED_TRANSITIONS = {
    "pending": {"approved", "denied", "expired"},
    "approved": {"executed"},
}


class ApprovalError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def arguments_digest(arguments: dict[str, Any]) -> str:
    canonical = json.dumps(arguments, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def transition(current: str, target: str) -> str:
    if target not in ALLOWED_TRANSITIONS.get(current, set()):
        raise ApprovalError(409, "INVALID_TRANSITION", f"Approval cannot move from {current} to {target}.")
    return target


def effective_status(status: str, expires_at: datetime, now: datetime) -> str:
    if status == "pending" and now >= expires_at:
        return "expired"
    return status


def check_decider(approval: dict[str, Any], principal: Principal, now: datetime) -> None:
    """Raise ApprovalError unless this principal may decide this approval right now."""
    if approval["tenant_id"] != principal.tenant_id:
        # Same answer as a missing record: other tenants' approvals are invisible.
        raise ApprovalError(404, "NOT_FOUND", "Approval not found.")
    if ROLE_RANK.get(principal.role, -1) < ROLE_RANK["approver"]:
        raise ApprovalError(403, "ROLE_NOT_PERMITTED", "Only approvers may decide approvals.")
    if approval["requested_by"] == principal.caller_id:
        raise ApprovalError(403, "SELF_APPROVAL_FORBIDDEN", "Requesters cannot approve their own actions.")
    status = effective_status(approval["status"], approval["expires_at"], now)
    if status == "expired":
        raise ApprovalError(409, "APPROVAL_EXPIRED", "The approval window has closed. Submit a new request.")
    if status != "pending":
        raise ApprovalError(409, "APPROVAL_NOT_PENDING", f"Approval is already {status}.")


def verify_digest(arguments: dict[str, Any], expected_sha256: str) -> bool:
    return arguments_digest(arguments) == expected_sha256
