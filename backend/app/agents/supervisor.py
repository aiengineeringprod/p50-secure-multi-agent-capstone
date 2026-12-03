"""Supervisor node. It owns the step budget and routes to specialists through the explicit routing policy."""

from __future__ import annotations

from typing import Any

from ..graph.routing import decide_next
from .base import RunDeps


def make_supervisor(deps: RunDeps):
    async def supervisor(state: dict[str, Any]) -> dict[str, Any]:
        steps = int(state.get("steps", 0)) + 1
        update = {"steps": steps}
        snapshot_state = {**state, **update}
        next_node, reason = decide_next(snapshot_state, deps.settings.max_steps)
        update.update({"next": next_node, "route_reason": reason})
        deps.snapshot = {**snapshot_state, **update}
        return update

    return supervisor
