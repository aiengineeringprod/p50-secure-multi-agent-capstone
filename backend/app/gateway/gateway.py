"""The tool gateway: the single enforcement point in front of every tool.

Order for every call:
  rate limit -> record intent -> policy (deny by default) -> payload bounds -> schema validation
  -> approval gate (high risk becomes a pending approval, never an execution) -> audit intent (fail closed)
  -> execute (deadline, bounded retries for transient reads, unknown outcome for writes) -> redact -> audit completion.
Every stage is recorded on the tool call, so a denial or an outcome can be inspected later.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from ..config import Settings
from ..security.approval import arguments_digest, verify_digest
from ..security.audit import AuditLog
from ..security.authn import Principal
from ..security.payload import check_payload
from ..security.policy import Decision, PolicyEngine
from ..security.rate_limit import TokenBucketLimiter
from ..security.redaction import redact_value
from ..store import Store
from ..telemetry import APPROVALS, POLICY_DECISIONS, TOOL_CALLS, TOOL_SECONDS
from ..tools.base import ToolAdapter, ToolContext, ToolFailure, TransientToolError
from ..trace import TraceBuffer
from .validate import validate_arguments

logger = logging.getLogger("p50.gateway")
BACKOFF_CAP_SECONDS = 0.5


@dataclass
class CallContext:
    run_id: str
    principal: Principal
    request_id: str
    deadline_seconds: float
    max_retries: int
    simulate: str
    trace: TraceBuffer


@dataclass
class ToolOutcome:
    tool_call_id: str
    tool: str
    status: str
    decision: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    approval_id: str | None = None
    attempts: int = 0
    stages: list[dict[str, Any]] = field(default_factory=list)


class _Stages:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def add(self, name: str, outcome: str, code: str | None = None, detail: str = "") -> None:
        self.items.append({"name": name, "outcome": outcome, "code": code, "detail": detail})


class Gateway:
    def __init__(
        self,
        *,
        settings: Settings,
        registry: dict[str, ToolAdapter],
        policy: PolicyEngine,
        store: Store,
        audit: AuditLog,
        limiter: TokenBucketLimiter,
        provider: Any,
    ):
        self.settings = settings
        self.registry = registry
        self.policy = policy
        self.store = store
        self.audit = audit
        self.limiter = limiter
        self.provider = provider

    # ---- entry point for a new call -----------------------------------------------------------
    async def invoke(
        self, ctx: CallContext, tool: str, arguments: dict[str, Any], *, provenance: str = "user_task"
    ) -> ToolOutcome:
        principal = ctx.principal
        adapter = self.registry.get(tool)
        tool_call_id = str(uuid.uuid4())
        stages = _Stages()
        digest = arguments_digest(arguments)
        arg_keys = sorted(str(k) for k in arguments)[:20]
        action_class = adapter.action_class if adapter else "unknown"
        stages.add("authenticate", "pass", None, "identity from credential")

        with ctx.trace.span("gateway.rate_limit", tool=tool) as span:
            allowed = self.limiter.allow(f"{principal.tenant_id}:{principal.caller_id}:{tool}")
            span["attributes"]["allowed"] = allowed
        if not allowed:
            stages.add("rate_limit", "deny", "RATE_LIMITED", "token bucket empty")
            TOOL_CALLS.labels(tool=tool, status="rate_limited").inc()
            await self._audit_event("tool_call.rate_limited", ctx, tool, tool_call_id, None, digest)
            return ToolOutcome(
                tool_call_id,
                tool,
                "rate_limited",
                stages=stages.items,
                error={
                    "code": "RATE_LIMITED",
                    "message": "Rate limit reached; retry after a pause.",
                    "retryable": True,
                    "category": "rate_limit",
                },
            )

        await self.store.create_tool_call(
            {
                "id": tool_call_id,
                "run_id": ctx.run_id,
                "tenant_id": principal.tenant_id,
                "tool": tool,
                "action_class": action_class,
                "status": "in_progress",
                "args_sha256": digest,
                "arg_keys": arg_keys,
                "provenance": provenance,
                "decision": None,
                "stages": [],
            }
        )

        # 1. policy: deny by default, then payload bounds
        with ctx.trace.span("gateway.policy", tool=tool) as span:
            decision = self.policy.decide(principal, tool, arguments)
            if decision.outcome != "deny":
                bound = check_payload(
                    arguments, max_bytes=self.settings.max_arguments_bytes, max_depth=self.settings.max_arguments_depth
                )
                if bound:
                    decision = Decision(
                        "deny", bound, "Arguments exceed the payload bounds.", "R0-bounds", self.policy.version
                    )
            span["attributes"].update({"outcome": decision.outcome, "code": decision.code or "none"})
        POLICY_DECISIONS.labels(outcome=decision.outcome, code=decision.code or "none").inc()
        decision_dict = {**decision.as_dict(), "provenance": provenance}
        if decision.outcome == "deny":
            stages.add("policy", "deny", decision.code, decision.reason)
            return await self._finish(
                ctx,
                tool_call_id,
                tool,
                "denied",
                decision_dict,
                stages,
                None,
                None,
                {
                    "code": decision.code or "DENIED",
                    "message": decision.reason,
                    "retryable": False,
                    "category": "authorization",
                },
                0,
                digest,
                "tool_call.denied",
            )
        stages.add("policy", "pass", decision.code, decision.rule)

        # 2. schema validation
        with ctx.trace.span("gateway.validate", tool=tool) as span:
            problems = validate_arguments(adapter.input_schema, arguments) if adapter else ["tool: unknown"]
            span["attributes"]["problems"] = len(problems)
        if problems:
            stages.add("validate", "fail", "VALIDATION_FAILED", "; ".join(problems[:5])[:300])
            return await self._finish(
                ctx,
                tool_call_id,
                tool,
                "rejected",
                decision_dict,
                stages,
                None,
                None,
                {
                    "code": "VALIDATION_FAILED",
                    "message": "Arguments failed schema validation: " + "; ".join(problems[:5])[:300],
                    "retryable": False,
                    "category": "validation",
                },
                0,
                digest,
                "tool_call.rejected",
            )
        stages.add("validate", "pass", None, "arguments match the tool schema")

        # 3. approval gate: a high-risk call becomes a pending approval bound to the argument digest
        if decision.outcome == "require_approval":
            with ctx.trace.span("gateway.approval", tool=tool) as span:
                approval_id = str(uuid.uuid4())
                expires = datetime.now(UTC) + timedelta(seconds=self.settings.approval_ttl_seconds)
                await self.store.create_approval(
                    {
                        "id": approval_id,
                        "tenant_id": principal.tenant_id,
                        "run_id": ctx.run_id,
                        "tool_call_id": tool_call_id,
                        "tool": tool,
                        "arguments": arguments,
                        "args_sha256": digest,
                        "provenance": provenance,
                        "requested_by": principal.caller_id,
                        "requested_role": principal.role,
                        "expires_at": expires,
                    }
                )
                span["attributes"]["approval_id_present"] = True
            stages.add("approval", "pending", "APPROVAL_REQUIRED", "waiting for a human approver")
            APPROVALS.labels(decision="requested").inc()
            await self.store.update_tool_call(
                principal.tenant_id,
                tool_call_id,
                status="pending_approval",
                decision=decision_dict,
                stages=stages.items,
                attempts=0,
                output=None,
                error=None,
                completed=False,
            )
            await self._audit_event(
                "approval.requested",
                ctx,
                tool,
                tool_call_id,
                decision_dict,
                digest,
                extra={"approval_id": approval_id, "provenance": provenance},
            )
            return ToolOutcome(
                tool_call_id,
                tool,
                "pending_approval",
                decision=decision_dict,
                approval_id=approval_id,
                stages=stages.items,
            )

        # 4. audit intent, fail closed: no side effect without a durable record of the attempt
        try:
            with ctx.trace.span("gateway.audit.intent", tool=tool):
                await self._audit_event("tool_call.intent", ctx, tool, tool_call_id, decision_dict, digest)
        except Exception as exc:  # noqa: BLE001 - any sink failure blocks execution
            logger.error("audit_intent_failed type=%s", type(exc).__name__)
            stages.add("audit", "fail", "AUDIT_UNAVAILABLE", "intent not persisted; tool not executed")
            return await self._finish(
                ctx,
                tool_call_id,
                tool,
                "failed",
                decision_dict,
                stages,
                None,
                None,
                {
                    "code": "AUDIT_UNAVAILABLE",
                    "message": "Audit sink unavailable; the tool was not executed.",
                    "retryable": True,
                    "category": "internal",
                },
                0,
                digest,
                None,
            )

        status, output, error, attempts = await self._execute(adapter, arguments, ctx, tool_call_id, stages)
        return await self._finish(
            ctx,
            tool_call_id,
            tool,
            status,
            decision_dict,
            stages,
            output,
            None,
            error,
            attempts,
            digest,
            "tool_call.completed",
        )

    # ---- approved execution (called by ApprovalService after a human decision) ----------------
    async def execute_approved(self, *, approval: dict[str, Any], ctx: CallContext) -> ToolOutcome:
        tool = approval["tool"]
        tool_call_id = str(approval["tool_call_id"])
        adapter = self.registry.get(tool)
        arguments = dict(approval["arguments"])
        digest = approval["args_sha256"]
        stages = _Stages()
        stages.add("approval", "pass", None, f"approved by a human; decided by {approval.get('decided_by')}")
        if not verify_digest(arguments, digest):
            stages.add(
                "integrity", "fail", "ARGUMENT_TAMPERING", "stored arguments no longer match the approved digest"
            )
            return await self._finish(
                ctx,
                tool_call_id,
                tool,
                "failed",
                None,
                stages,
                None,
                None,
                {
                    "code": "ARGUMENT_TAMPERING",
                    "message": "Approved arguments changed; nothing executed.",
                    "retryable": False,
                    "category": "integrity",
                },
                0,
                digest,
                "tool_call.completed",
            )
        requester = Principal(approval["tenant_id"], approval["requested_by"], approval["requested_role"])
        decision = self.policy.decide(requester, tool, arguments)
        if decision.outcome == "deny":
            stages.add("policy", "deny", decision.code, "policy changed since the request")
            return await self._finish(
                ctx,
                tool_call_id,
                tool,
                "denied",
                decision.as_dict(),
                stages,
                None,
                None,
                {
                    "code": decision.code or "DENIED",
                    "message": decision.reason,
                    "retryable": False,
                    "category": "authorization",
                },
                0,
                digest,
                "tool_call.denied",
            )
        problems = validate_arguments(adapter.input_schema, arguments) if adapter else ["tool: unknown"]
        if problems:
            stages.add("validate", "fail", "VALIDATION_FAILED", "; ".join(problems[:5])[:300])
            return await self._finish(
                ctx,
                tool_call_id,
                tool,
                "rejected",
                decision.as_dict(),
                stages,
                None,
                None,
                {
                    "code": "VALIDATION_FAILED",
                    "message": "Approved arguments no longer validate.",
                    "retryable": False,
                    "category": "validation",
                },
                0,
                digest,
                "tool_call.rejected",
            )
        await self._audit_event(
            "tool_call.intent",
            ctx,
            tool,
            tool_call_id,
            decision.as_dict(),
            digest,
            extra={"approved_by": approval.get("decided_by")},
        )
        status, output, error, attempts = await self._execute(adapter, arguments, ctx, tool_call_id, stages)
        APPROVALS.labels(decision="executed" if status == "succeeded" else "failed").inc()
        return await self._finish(
            ctx,
            tool_call_id,
            tool,
            status,
            decision.as_dict(),
            stages,
            output,
            None,
            error,
            attempts,
            digest,
            "tool_call.completed",
        )

    # ---- execution with deadline, bounded retry and unknown outcome -------------------------
    async def _execute(
        self,
        adapter: ToolAdapter | None,
        arguments: dict[str, Any],
        ctx: CallContext,
        tool_call_id: str,
        stages: _Stages,
    ) -> tuple[str, dict | None, dict | None, int]:
        assert adapter is not None
        deadline = min(self.settings.tool_deadline_seconds, ctx.deadline_seconds)
        max_retries = min(ctx.max_retries, self.settings.max_retries_cap)
        started = time.monotonic()
        attempts = 0
        idempotency_key = f"{ctx.run_id}:{tool_call_id}"
        while True:
            attempts += 1
            remaining = deadline - (time.monotonic() - started)
            if remaining <= 0:
                stages.add("execute", "fail", "DEPENDENCY_TIMEOUT", f"{attempts - 1} attempt(s)")
                return self._timeout_outcome(adapter, attempts)
            tool_ctx = ToolContext(
                run_id=ctx.run_id,
                tenant_id=ctx.principal.tenant_id,
                caller_id=ctx.principal.caller_id,
                role=ctx.principal.role,
                idempotency_key=idempotency_key,
                attempt=attempts,
                simulate=ctx.simulate,
                store=self.store,
                provider=self.provider,
            )
            call_started = time.perf_counter()
            try:
                with ctx.trace.span("gateway.execute", tool=adapter.name, attempt=attempts):
                    output = await asyncio.wait_for(adapter.run(arguments, tool_ctx), timeout=remaining)
                TOOL_SECONDS.labels(tool=adapter.name).observe(time.perf_counter() - call_started)
                redacted, redactions = redact_value(output)
                stages.add("execute", "pass", None, f"{attempts} attempt(s); {redactions} value(s) redacted")
                return "succeeded", redacted, None, attempts
            except TimeoutError:
                if adapter.action_class == "write":
                    stages.add(
                        "execute",
                        "unknown",
                        "UNKNOWN_REMOTE_OUTCOME",
                        "no confirmation before the deadline; the side effect may have happened",
                    )
                    return (
                        "unknown_outcome",
                        None,
                        {
                            "code": "UNKNOWN_REMOTE_OUTCOME",
                            "message": "The write did not confirm before the deadline. Reconcile before retrying.",
                            "retryable": False,
                            "category": "unknown_remote_outcome",
                        },
                        attempts,
                    )
                if attempts <= max_retries:
                    await asyncio.sleep(self._backoff(attempts))
                    continue
                stages.add("execute", "fail", "DEPENDENCY_TIMEOUT", f"{attempts} attempt(s)")
                return self._timeout_outcome(adapter, attempts)
            except TransientToolError:
                if attempts <= max_retries:
                    await asyncio.sleep(self._backoff(attempts))
                    continue
                stages.add("execute", "fail", "DEPENDENCY_UNAVAILABLE", f"{attempts} attempt(s)")
                return (
                    "failed",
                    None,
                    {
                        "code": "DEPENDENCY_UNAVAILABLE",
                        "message": "The tool dependency stayed unavailable after bounded retries.",
                        "retryable": adapter.action_class == "read",
                        "category": "dependency_unavailable",
                    },
                    attempts,
                )
            except ToolFailure as exc:
                stages.add("execute", "fail", exc.code, exc.message[:200])
                return (
                    "failed",
                    None,
                    {"code": exc.code, "message": exc.message, "retryable": False, "category": "tool_error"},
                    attempts,
                )
            except Exception as exc:  # noqa: BLE001 - never leak internals; log the type only
                logger.error("tool_failed type=%s tool=%s", type(exc).__name__, adapter.name)
                stages.add("execute", "fail", "INTERNAL_FAILURE", "unexpected error")
                return (
                    "failed",
                    None,
                    {
                        "code": "INTERNAL_FAILURE",
                        "message": "Unexpected gateway failure.",
                        "retryable": False,
                        "category": "internal",
                    },
                    attempts,
                )

    def _timeout_outcome(self, adapter: ToolAdapter, attempts: int) -> tuple[str, None, dict, int]:
        return (
            "timed_out",
            None,
            {
                "code": "DEPENDENCY_TIMEOUT",
                "message": "The tool exceeded its deadline.",
                "retryable": True,
                "category": "dependency_timeout",
            },
            attempts,
        )

    def _backoff(self, attempt: int) -> float:
        return min(BACKOFF_CAP_SECONDS, self.settings.backoff_base_seconds * (2 ** (attempt - 1)))

    # ---- completion ------------------------------------------------------------------------
    async def _finish(
        self,
        ctx: CallContext,
        tool_call_id: str,
        tool: str,
        status: str,
        decision: dict | None,
        stages: _Stages,
        output: dict | None,
        approval_id: str | None,
        error: dict | None,
        attempts: int,
        digest: str,
        audit_type: str | None,
    ) -> ToolOutcome:
        if audit_type:
            try:
                with ctx.trace.span("gateway.audit.complete", tool=tool):
                    await self._audit_event(
                        audit_type,
                        ctx,
                        tool,
                        tool_call_id,
                        decision,
                        digest,
                        extra={"status": status, "attempts": attempts, "error_code": (error or {}).get("code")},
                    )
                stages.add("audit", "pass", None, "decision and outcome persisted")
            except Exception as exc:  # noqa: BLE001
                logger.error("audit_write_failed type=%s", type(exc).__name__)
                stages.add("audit", "fail", "AUDIT_WRITE_FAILED", "completion could not be persisted")
        completed = status not in {"pending_approval", "in_progress"}
        await self.store.update_tool_call(
            ctx.principal.tenant_id,
            tool_call_id,
            status=status,
            decision=decision,
            stages=stages.items,
            attempts=attempts,
            output=output,
            error=error,
            completed=completed,
        )
        TOOL_CALLS.labels(tool=tool, status=status).inc()
        return ToolOutcome(
            tool_call_id,
            tool,
            status,
            decision=decision,
            output=output,
            error=error,
            approval_id=approval_id,
            attempts=attempts,
            stages=stages.items,
        )

    async def _audit_event(
        self,
        event_type: str,
        ctx: CallContext,
        tool: str,
        tool_call_id: str,
        decision: dict | None,
        digest: str,
        extra: dict[str, Any] | None = None,
    ) -> None:
        detail: dict[str, Any] = {
            "tool": tool,
            "tool_call_id": tool_call_id,
            "caller_id": ctx.principal.caller_id,
            "role": ctx.principal.role,
            "args_sha256": digest,
            "policy_version": self.policy.version,
            "request_id": ctx.request_id,
            "decision": decision,
        }
        detail.update(extra or {})
        await self.audit.append(
            tenant_id=ctx.principal.tenant_id, event_type=event_type, run_id=ctx.run_id, detail=detail
        )
