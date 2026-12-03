"""Planning agent. The model proposes tool calls. Each proposal is validated before it can reach the gateway."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..providers.base import ProviderUnavailable
from .base import RunDeps

MAX_PROPOSALS = 5


class PlannedCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: str = Field(min_length=3, max_length=64, pattern=r"^[a-z_]+$")
    arguments: dict[str, Any]
    provenance: Literal["user_task", "retrieved_content"]


def make_planning(deps: RunDeps):
    async def planning(state: dict[str, Any]) -> dict[str, Any]:
        completed = [*state.get("completed", []), "planning"]
        try:
            plan = await deps.provider.plan(
                state["task"], state.get("hits", []), trust_retrieved=deps.settings.planner_trust_retrieved
            )
        except ProviderUnavailable:
            return {"completed": completed, "error_code": "DEPENDENCY_UNAVAILABLE", "plan": [], "proposals": []}
        deps.record_model_call(plan.tokens)
        accepted: list[dict[str, Any]] = []
        for raw in plan.proposals[:MAX_PROPOSALS]:
            try:
                accepted.append(PlannedCall.model_validate(raw).model_dump())
            except ValidationError:
                continue  # malformed model output is dropped and never reaches the gateway
        return {"completed": completed, "plan": plan.steps, "proposals": accepted}

    return planning
