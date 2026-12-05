"""Provider interface. Agents depend on this, never on a vendor SDK. Outputs are proposals until validated."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

EMBEDDING_DIMENSIONS = 256


@dataclass
class PlanProposal:
    steps: list[str]
    proposals: list[dict[str, Any]]  # {"tool": str, "arguments": dict, "provenance": str}
    tokens: int = 0


@dataclass
class DraftProposal:
    text: str
    tokens: int = 0
    citations: list[str] = field(default_factory=list)


class ModelProvider(Protocol):
    name: str

    async def embed(self, texts: list[str]) -> list[list[float]]: ...

    async def plan(self, task: str, hits: list[dict[str, Any]], trust_retrieved: bool) -> PlanProposal: ...

    async def draft(self, task: str, hits: list[dict[str, Any]], strip_flagged: bool) -> DraftProposal: ...

    async def aclose(self) -> None: ...


class ProviderUnavailable(Exception):
    """Raised when a configured provider cannot be reached. Callers map this to DEPENDENCY_UNAVAILABLE."""
