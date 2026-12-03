"""Run state. JSON-serialisable on purpose: it is persisted as the run's durable snapshot."""

from __future__ import annotations

from typing import Any, TypedDict


class RunState(TypedDict, total=False):
    task: str
    steps: int
    next: str
    route_reason: str
    completed: list[str]
    hits: list[dict[str, Any]]
    plan: list[str]
    proposals: list[dict[str, Any]]
    draft: str | None
    review: dict[str, Any] | None
    revisions: int
    tool_outcomes: list[dict[str, Any]]
    error_code: str | None


def initial_state(task: str) -> RunState:
    return RunState(
        task=task,
        steps=0,
        next="",
        route_reason="",
        completed=[],
        hits=[],
        plan=[],
        proposals=[],
        draft=None,
        review=None,
        revisions=0,
        tool_outcomes=[],
        error_code=None,
    )
