"""Routing policy. A pure function over state, so every handoff can be unit-tested without a model."""

from __future__ import annotations

from typing import Any


def decide_next(state: dict[str, Any], max_steps: int) -> tuple[str, str]:
    if state.get("error_code"):
        return "finish", "error"
    if int(state.get("steps", 0)) >= max_steps:
        return "finish", "budget"
    done = set(state.get("completed", []))
    for agent in ("retrieval", "planning", "writing", "reviewer"):
        if agent not in done:
            return agent, f"{agent} has not run"
    verdict = (state.get("review") or {}).get("verdict")
    if verdict == "approve" and "actions" not in done:
        return "actions", "actions"
    if verdict == "approve":
        return "finish", "done"
    return "finish", "reject"
