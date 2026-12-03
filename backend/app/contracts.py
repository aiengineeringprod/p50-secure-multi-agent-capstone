"""Versioned API contracts. Requests forbid unknown fields, so tenant or caller identity cannot be supplied in a body."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_VERSION = "p50.v1"
RUN_STATUSES = (
    "completed",
    "pending_approval",
    "rejected",
    "failed",
    "timed_out",
    "budget_exhausted",
    "needs_reconciliation",
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunCreate(Strict):
    task: str = Field(
        min_length=3,
        max_length=1000,
        description="The user's request, treated as the only source of intent.",
        examples=["Summarize the refund policy for customers and open a ticket to track it."],
    )
    purpose: str = Field(min_length=3, max_length=200, examples=["Answer a refund question for a support agent"])
    correlation_id: str = Field(default="corr-local", max_length=64, examples=["corr-2026-12-03-001"])
    deadline_seconds: float = Field(default=10, gt=0, le=30, description="Overall run deadline.")
    max_retries: int = Field(default=1, ge=0, le=3, description="Bounded retries for transient read failures.")
    fault: Literal["none", "read_transient", "write_timeout"] = Field(
        default="none", description="Fault injection. Honoured only when ENABLE_FAULT_INJECTION is true."
    )


class ApprovalDecision(Strict):
    decision: Literal["approve", "deny"]
    reason: str = Field(default="", max_length=300, examples=["Recipient confirmed in ticket 4411"])


class StageView(BaseModel):
    name: str
    outcome: str
    code: str | None = None
    detail: str = ""


class DecisionView(BaseModel):
    outcome: str
    code: str | None
    reason: str
    rule: str
    policy_version: str


class ErrorInfo(BaseModel):
    code: str
    message: str
    retryable: bool = False


class ToolCallView(BaseModel):
    id: str
    tool: str
    action_class: str
    status: str
    provenance: str
    args_sha256: str
    arg_keys: list[str]
    decision: DecisionView | None
    stages: list[StageView]
    attempts: int
    output: dict[str, Any] | None = None
    error: ErrorInfo | None = None
    created_at: datetime
    completed_at: datetime | None = None


class ApprovalView(BaseModel):
    id: str
    run_id: str
    tool_call_id: str
    tool: str
    status: str
    provenance: str
    args_sha256: str
    arguments: dict[str, Any]
    requested_by: str
    decided_by: str | None
    decided_at: datetime | None
    decision_reason: str | None
    expires_at: datetime
    created_at: datetime


class RetrievalHit(BaseModel):
    doc_key: str
    title: str
    classification: str
    chunk_index: int
    score: float
    excerpt: str
    trust: str = "untrusted-data"
    injection_flags: list[str] = []


class ReviewView(BaseModel):
    verdict: str
    findings: list[str]
    revisions: int


class UsageView(BaseModel):
    model_calls: int
    tokens_estimated: int
    cost_usd_estimate: float


class RunView(BaseModel):
    id: str
    tenant_id: str
    caller_id: str
    role: str
    status: str
    task: str
    purpose: str
    correlation_id: str
    request_id: str
    policy_version: str
    trace_id: str
    plan: list[str]
    retrieval: list[RetrievalHit]
    draft: str | None
    review: ReviewView | None
    proposals: list[dict[str, Any]]
    tool_calls: list[ToolCallView]
    approvals: list[ApprovalView]
    usage: UsageView
    error_code: str | None
    created_at: datetime
    updated_at: datetime


class SpanView(BaseModel):
    seq: int
    name: str
    started_ms: float
    duration_ms: float
    status: str
    attributes: dict[str, Any]


class AuditEventView(BaseModel):
    seq: int
    event_id: str
    event_type: str
    run_id: str | None
    detail: dict[str, Any]
    at: str
    hash: str


class SessionView(BaseModel):
    tenant_id: str
    caller_id: str
    role: str
    clearance: list[str]
    model_provider: str
    policy_version: str
    contract_version: str
