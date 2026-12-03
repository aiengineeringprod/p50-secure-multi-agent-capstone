"""Deny-by-default tool policy. This is the authority for every tool call, not the model.

Rules are evaluated in order. The first denial wins. A high-risk call is allowed only through approval.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .authn import ROLE_RANK, Principal

FORBIDDEN_ARGUMENT_KEYS = frozenset({"tenant_id", "tenant", "caller_id", "role", "tenant_scope"})


@dataclass(frozen=True)
class ToolSpec:
    name: str
    action_class: str  # read | write
    risk: str  # low | high
    min_role: str
    external: bool = False
    sensitive: bool = False
    description: str = ""


TOOL_SPECS: dict[str, ToolSpec] = {
    spec.name: spec
    for spec in [
        ToolSpec("kb_search", "read", "low", "reader", description="Access-filtered knowledge base search."),
        ToolSpec("ticket_create", "write", "low", "operator", description="Create an internal follow-up ticket."),
        ToolSpec(
            "email_send",
            "write",
            "high",
            "operator",
            external=True,
            description="Send an email to an allowlisted external domain. Requires approval.",
        ),
        ToolSpec(
            "records_export",
            "read",
            "high",
            "operator",
            sensitive=True,
            description="Export one customer record. Sensitive, so it requires approval.",
        ),
    ]
}


@dataclass(frozen=True)
class Decision:
    outcome: str  # allow | require_approval | deny
    code: str | None
    reason: str
    rule: str
    policy_version: str
    provenance: str = field(default="user_task")

    def as_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "code": self.code,
            "reason": self.reason,
            "rule": self.rule,
            "policy_version": self.policy_version,
        }


class PolicyEngine:
    def __init__(
        self,
        *,
        version: str,
        tenant_tools: dict[str, frozenset[str]],
        email_allowed_domains: frozenset[str],
        specs: dict[str, ToolSpec] | None = None,
    ):
        self.version = version
        self.tenant_tools = tenant_tools
        self.email_allowed_domains = email_allowed_domains
        self.specs = specs or TOOL_SPECS

    def _deny(self, code: str, rule: str, reason: str) -> Decision:
        return Decision("deny", code, reason, rule, self.version)

    def decide(self, principal: Principal, tool: str, arguments: dict[str, Any]) -> Decision:
        spec = self.specs.get(tool)
        if spec is None:
            return self._deny("TOOL_NOT_REGISTERED", "R1-registry", "Tool is not in the registry.")
        if tool not in self.tenant_tools.get(principal.tenant_id, frozenset()):
            return self._deny("TENANT_TOOL_DISABLED", "R2-tenant", "Tool is not enabled for this tenant.")
        if ROLE_RANK.get(principal.role, -1) < ROLE_RANK[spec.min_role]:
            return self._deny("ROLE_NOT_PERMITTED", "R3-role", f"Requires role {spec.min_role} or higher.")
        scoped = FORBIDDEN_ARGUMENT_KEYS.intersection(arguments)
        if scoped:
            return self._deny(
                "TENANT_SCOPE_IN_ARGUMENTS",
                "R4-scope",
                "Tenant and identity come from the credential, not from tool arguments.",
            )
        if spec.external:
            recipient = str(arguments.get("to", "")).lower()
            domain = recipient.rsplit("@", 1)[-1] if "@" in recipient else ""
            if domain not in self.email_allowed_domains:
                return self._deny(
                    "RECIPIENT_NOT_ALLOWED", "R5-egress", "Recipient domain is not on the egress allowlist."
                )
        if spec.risk == "high":
            return Decision(
                "require_approval",
                "APPROVAL_REQUIRED",
                "High-risk action needs a human approver.",
                "R6-high-risk",
                self.version,
            )
        return Decision("allow", None, "Low-risk action within the caller's role.", "R7-low-risk", self.version)

    def catalog_for(self, principal: Principal) -> list[dict[str, Any]]:
        """Caller-level view: tenant and role rules only. Argument-level rules run per call."""
        rows = []
        enabled = self.tenant_tools.get(principal.tenant_id, frozenset())
        for name, spec in sorted(self.specs.items()):
            role_ok = ROLE_RANK.get(principal.role, -1) >= ROLE_RANK[spec.min_role]
            if name not in enabled:
                decision = "deny"
            elif not role_ok:
                decision = "deny"
            elif spec.risk == "high":
                decision = "require_approval"
            else:
                decision = "allow"
            rows.append(
                {
                    "tool": name,
                    "action_class": spec.action_class,
                    "risk": spec.risk,
                    "min_role": spec.min_role,
                    "external": spec.external,
                    "sensitive": spec.sensitive,
                    "description": spec.description,
                    "enabled_for_tenant": name in enabled,
                    "decision_for_caller": decision,
                }
            )
        return rows
