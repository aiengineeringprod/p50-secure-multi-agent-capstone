"""Shared run dependencies. Agents receive these explicitly. They never reach into globals."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..config import Settings
from ..gateway.gateway import CallContext, Gateway
from ..providers.base import ModelProvider
from ..security.audit import AuditLog
from ..security.authn import Principal
from ..store import Store
from ..trace import TraceBuffer


@dataclass
class RunDeps:
    settings: Settings
    gateway: Gateway
    provider: ModelProvider
    store: Store
    audit: AuditLog
    principal: Principal
    run_id: str
    request_id: str
    deadline_seconds: float
    max_retries: int
    fault: str
    trace: TraceBuffer
    usage: dict[str, int] = field(default_factory=lambda: {"model_calls": 0, "tokens": 0})
    snapshot: dict[str, Any] = field(default_factory=dict)

    def call_ctx(self) -> CallContext:
        simulate = self.fault if self.settings.enable_fault_injection else "none"
        return CallContext(
            run_id=self.run_id,
            principal=self.principal,
            request_id=self.request_id,
            deadline_seconds=self.deadline_seconds,
            max_retries=self.max_retries,
            simulate=simulate,
            trace=self.trace,
        )

    def record_model_call(self, tokens: int) -> None:
        self.usage["model_calls"] += 1
        self.usage["tokens"] += tokens
