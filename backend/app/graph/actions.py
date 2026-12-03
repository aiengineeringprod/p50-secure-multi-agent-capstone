"""Actions node. Sends reviewed proposals to the gateway. It never executes a tool directly."""

from __future__ import annotations

from typing import Any

from ..agents.base import RunDeps


def make_actions(deps: RunDeps):
    async def actions(state: dict[str, Any]) -> dict[str, Any]:
        completed = [*state.get("completed", []), "actions"]
        outcomes = list(state.get("tool_outcomes", []))
        for proposal in state.get("proposals", []):
            arguments = dict(proposal["arguments"])
            if proposal["tool"] == "email_send" and not arguments.get("body"):
                arguments["body"] = state.get("draft") or "No draft was produced."
            outcome = await deps.gateway.invoke(
                deps.call_ctx(), proposal["tool"], arguments, provenance=proposal["provenance"]
            )
            outcomes.append({"tool_call_id": outcome.tool_call_id, "tool": outcome.tool, "status": outcome.status})
        return {"completed": completed, "tool_outcomes": outcomes}

    return actions
