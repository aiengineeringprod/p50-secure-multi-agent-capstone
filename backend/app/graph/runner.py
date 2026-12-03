"""Runs the compiled supervisor graph. The run deadline is enforced by the caller with asyncio.wait_for."""

from __future__ import annotations

from typing import Any

from ..agents.base import RunDeps
from .builder import build_graph
from .state import initial_state


async def run_graph(deps: RunDeps, task: str) -> dict[str, Any]:
    graph = build_graph(deps)
    state = initial_state(task)
    deps.snapshot = dict(state)
    return await graph.ainvoke(state, config={"recursion_limit": 80})
