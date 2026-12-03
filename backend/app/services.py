"""Application services: run orchestration, approval decisions and access-filtered retrieval.

Services hold no request state. They take the principal from the API layer, so tenant scope always comes from the credential.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from .agents.base import RunDeps
from .config import Settings
from .contracts import ApprovalDecision, RunCreate
from .errors import DomainError
from .gateway.gateway import CallContext, Gateway
from .graph.runner import run_graph
from .providers.base import ModelProvider
from .security.access_filter import retrieval_scope
from .security.approval import ApprovalError, check_decider, transition
from .security.audit import AuditLog
from .security.authn import Principal
from .security.policy import PolicyEngine
from .security.rate_limit import TokenBucketLimiter
from .store import Store
from .telemetry import APPROVALS, RUN_SECONDS, RUNS
from .tools.registry import build_registry
from .trace import TraceBuffer
from .views import base_status, derive_status, persisted_state, run_view

logger = logging.getLogger("p50.services")


@dataclass
class Platform:
    settings: Settings
    store: Store
    audit: AuditLog
    provider: ModelProvider
    policy: PolicyEngine
    gateway: Gateway


def build_platform(settings: Settings, store: Store, audit: AuditLog, provider: ModelProvider) -> Platform:
    policy = PolicyEngine(
        version=settings.policy_version,
        tenant_tools=settings.tenant_tools,
        email_allowed_domains=settings.email_allowed_domains,
    )
    limiter = TokenBucketLimiter(settings.rate_limit_capacity, settings.rate_limit_refill_per_second)
    gateway = Gateway(
        settings=settings,
        registry=build_registry(),
        policy=policy,
        store=store,
        audit=audit,
        limiter=limiter,
        provider=provider,
    )
    return Platform(settings, store, audit, provider, policy, gateway)


def _canonical_sha(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


class RunService:
    def __init__(self, platform: Platform):
        self.p = platform

    async def create(
        self, principal: Principal, body: RunCreate, *, idempotency_key: str | None, request_id: str
    ) -> tuple[dict[str, Any], bool]:
        store = self.p.store
        key = idempotency_key or str(uuid.uuid4())
        request_sha = _canonical_sha(body.model_dump())
        existing = await store.run_by_idempotency(principal.tenant_id, key)
        if existing is not None:
            if existing["request_sha256"] != request_sha:
                raise DomainError(
                    409, "IDEMPOTENCY_CONFLICT", "This Idempotency-Key was used with a different request."
                )
            return await self.get(principal, str(existing["id"])), False

        run_id = str(uuid.uuid4())
        trace = TraceBuffer(uuid.uuid4().hex)
        await store.create_run(
            {
                "id": run_id,
                "tenant_id": principal.tenant_id,
                "caller_id": principal.caller_id,
                "role": principal.role,
                "idempotency_key": key,
                "request_sha256": request_sha,
                "task": body.task,
                "purpose": body.purpose,
                "correlation_id": body.correlation_id,
                "request_id": request_id,
                "status": "running",
                "state": {},
                "policy_version": self.p.settings.policy_version,
                "trace_id": trace.trace_id,
            }
        )
        await self.p.audit.append(
            tenant_id=principal.tenant_id,
            event_type="run.created",
            run_id=run_id,
            detail={
                "caller_id": principal.caller_id,
                "role": principal.role,
                "request_id": request_id,
                "policy_version": self.p.settings.policy_version,
            },
        )
        deps = RunDeps(
            settings=self.p.settings,
            gateway=self.p.gateway,
            provider=self.p.provider,
            store=store,
            audit=self.p.audit,
            principal=principal,
            run_id=run_id,
            request_id=request_id,
            deadline_seconds=min(body.deadline_seconds, self.p.settings.run_deadline_seconds),
            max_retries=body.max_retries,
            fault=body.fault,
            trace=trace,
        )
        started = time.perf_counter()
        final: dict[str, Any]
        try:
            final = await asyncio.wait_for(run_graph(deps, body.task), timeout=deps.deadline_seconds)
        except TimeoutError:
            final = {**deps.snapshot, "error_code": "RUN_DEADLINE"}
        except Exception as exc:  # noqa: BLE001 - internals never leak; the run is marked failed
            logger.error("run_failed type=%s run=%s", type(exc).__name__, run_id)
            final = {**deps.snapshot, "error_code": "INTERNAL_FAILURE"}

        tool_rows = await store.tool_calls_for(principal.tenant_id, run_id)
        base = base_status(final)
        status = derive_status(base, tool_rows)
        state = persisted_state(final, self.p.settings, deps.usage, base)
        await store.insert_spans(
            run_id,
            principal.tenant_id,
            [
                {
                    "name": s.name,
                    "started_ms": s.started_ms,
                    "duration_ms": s.duration_ms,
                    "status": s.status,
                    "attributes": s.attributes,
                }
                for s in trace.spans
            ],
        )
        await store.update_run(principal.tenant_id, run_id, status=status, state=state)
        await self.p.audit.append(
            tenant_id=principal.tenant_id,
            event_type="run.completed",
            run_id=run_id,
            detail={
                "status": status,
                "error_code": state["error_code"],
                "tool_calls": len(tool_rows),
                "steps": state["steps"],
            },
        )
        RUNS.labels(status=status).inc()
        RUN_SECONDS.observe(time.perf_counter() - started)
        return await self.get(principal, run_id), True

    async def get(self, principal: Principal, run_id: str) -> dict[str, Any]:
        run = await self.p.store.get_run(principal.tenant_id, run_id)
        if run is None or (principal.role == "reader" and run["caller_id"] != principal.caller_id):
            raise DomainError(404, "NOT_FOUND", "Run not found.")
        tool_rows = await self.p.store.tool_calls_for(principal.tenant_id, run_id)
        approval_rows = await self.p.store.approvals_for_run(principal.tenant_id, run_id)
        return run_view(run, tool_rows, approval_rows)

    async def list(self, principal: Principal, limit: int = 25) -> list[dict[str, Any]]:
        caller = principal.caller_id if principal.role == "reader" else None
        rows = await self.p.store.list_runs(principal.tenant_id, caller, limit)
        return [
            {
                "id": str(r["id"]),
                "status": r["status"],
                "task": r["task"],
                "caller_id": r["caller_id"],
                "role": r["role"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    async def trace(self, principal: Principal, run_id: str) -> list[dict[str, Any]]:
        await self.get(principal, run_id)  # same visibility rules as the run itself
        return await self.p.store.spans_for(principal.tenant_id, run_id)

    async def audit_events(self, principal: Principal, run_id: str) -> list[dict[str, Any]]:
        await self.get(principal, run_id)
        events = await self.p.audit.for_run(principal.tenant_id, run_id)
        return [e for e in events if e["tenant_id"] == principal.tenant_id]

    async def refresh_status(self, principal: Principal, run_id: str) -> None:
        run = await self.p.store.get_run(principal.tenant_id, run_id)
        if run is None:
            return
        state = run.get("state") or {}
        tool_rows = await self.p.store.tool_calls_for(principal.tenant_id, run_id)
        await self.p.store.update_run(
            principal.tenant_id, run_id, status=derive_status(state.get("status_base"), tool_rows), state=state
        )


class ApprovalService:
    def __init__(self, platform: Platform, runs: RunService):
        self.p = platform
        self.runs = runs

    async def list(self, principal: Principal, status: str | None) -> list[dict[str, Any]]:
        from .views import approval_view

        rows = await self.p.store.list_approvals(principal.tenant_id, status)
        return [approval_view(r) for r in rows]

    async def decide(
        self, principal: Principal, approval_id: str, body: ApprovalDecision, request_id: str
    ) -> dict[str, Any]:
        store = self.p.store
        approval = await store.get_approval(principal.tenant_id, approval_id)
        if approval is None:
            raise DomainError(404, "NOT_FOUND", "Approval not found.")
        now = datetime.now(UTC)
        try:
            check_decider(approval, principal, now)
        except ApprovalError as exc:
            raise DomainError(exc.status, exc.code, exc.message) from exc

        if body.decision == "deny":
            await store.set_approval_status(
                principal.tenant_id,
                approval_id,
                status="denied",
                decided_by=principal.caller_id,
                decided_at=now,
                reason=body.reason,
            )
            tool_call = await store.get_tool_call(principal.tenant_id, str(approval["tool_call_id"]))
            error = {
                "code": "APPROVAL_DENIED",
                "message": "A human approver denied this action.",
                "retryable": False,
                "category": "authorization",
            }
            await store.update_tool_call(
                principal.tenant_id,
                str(approval["tool_call_id"]),
                status="denied",
                decision=tool_call["decision"],
                stages=(tool_call["stages"] or [])
                + [{"name": "approval", "outcome": "deny", "code": "APPROVAL_DENIED", "detail": body.reason[:120]}],
                attempts=0,
                output=None,
                error=error,
                completed=True,
            )
            await self.p.audit.append(
                tenant_id=principal.tenant_id,
                event_type="approval.denied",
                run_id=str(approval["run_id"]),
                detail={
                    "approval_id": approval_id,
                    "tool": approval["tool"],
                    "decided_by": principal.caller_id,
                    "request_id": request_id,
                },
            )
            APPROVALS.labels(decision="denied").inc()
        else:
            transition(approval["status"], "approved")
            await store.set_approval_status(
                principal.tenant_id,
                approval_id,
                status="approved",
                decided_by=principal.caller_id,
                decided_at=now,
                reason=body.reason,
            )
            run = await store.get_run(principal.tenant_id, str(approval["run_id"]))
            trace = TraceBuffer(run["trace_id"])
            ctx = CallContext(
                run_id=str(approval["run_id"]),
                principal=principal,
                request_id=request_id,
                deadline_seconds=self.p.settings.tool_deadline_seconds,
                max_retries=0,
                simulate="none",
                trace=trace,
            )
            await self.p.audit.append(
                tenant_id=principal.tenant_id,
                event_type="approval.approved",
                run_id=str(approval["run_id"]),
                detail={
                    "approval_id": approval_id,
                    "tool": approval["tool"],
                    "decided_by": principal.caller_id,
                    "request_id": request_id,
                },
            )
            APPROVALS.labels(decision="approved").inc()
            approval = {**approval, "decided_by": principal.caller_id}
            await self.p.gateway.execute_approved(approval=approval, ctx=ctx)
            transition("approved", "executed")
            await store.set_approval_status(
                principal.tenant_id,
                approval_id,
                status="executed",
                decided_by=principal.caller_id,
                decided_at=now,
                reason=body.reason,
            )
            await store.insert_spans(
                str(approval["run_id"]),
                principal.tenant_id,
                [
                    {
                        "name": s.name,
                        "started_ms": s.started_ms,
                        "duration_ms": s.duration_ms,
                        "status": s.status,
                        "attributes": s.attributes,
                    }
                    for s in trace.spans
                ],
            )

        await self.runs.refresh_status(principal, str(approval["run_id"]))
        rows = await store.list_approvals(principal.tenant_id, None)
        from .views import approval_view

        return approval_view(next(r for r in rows if str(r["id"]) == approval_id))


class RetrievalService:
    def __init__(self, platform: Platform):
        self.p = platform

    async def search(self, principal: Principal, query: str, top_k: int) -> list[dict[str, Any]]:
        scope = retrieval_scope(principal)
        [embedding] = await self.p.provider.embed([query])
        rows = await self.p.store.search(
            tenant_id=scope.tenant_id, classifications=scope.classifications, embedding=embedding, top_k=top_k
        )
        await self.p.audit.append(
            tenant_id=principal.tenant_id,
            event_type="retrieval.query",
            run_id=None,
            detail={
                "caller_id": principal.caller_id,
                "role": principal.role,
                "classifications": list(scope.classifications),
                "result_count": len(rows),
                "doc_keys": sorted({r["doc_key"] for r in rows}),
            },
        )
        return [
            {
                "doc_key": r["doc_key"],
                "title": r["title"],
                "classification": r["classification"],
                "chunk_index": r["chunk_index"],
                "score": round(float(r["score"]), 4),
                "excerpt": str(r["content"])[:240],
                "trust": "untrusted-data",
            }
            for r in rows
        ]
