"""Tool adapter contract. Adapters implement behaviour and schema. Policy lives in security/policy.py."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..providers.base import ModelProvider
from ..store import Store


class ToolFailure(Exception):
    """A definite failure from the dependency. The side effect did not happen."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class TransientToolError(Exception):
    """A retryable failure. Reads and idempotent writes may be retried within the bound."""


@dataclass
class ToolContext:
    run_id: str
    tenant_id: str
    caller_id: str
    role: str
    idempotency_key: str
    attempt: int
    simulate: str
    store: Store
    provider: ModelProvider


class ToolAdapter:
    name: str = ""
    action_class: str = "read"
    description: str = ""
    input_schema: dict[str, Any] = {"type": "object", "additionalProperties": False}

    async def run(self, arguments: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError
