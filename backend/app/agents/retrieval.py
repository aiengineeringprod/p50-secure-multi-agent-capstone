"""Retrieval agent. It searches only through the gateway, so the access filter and audit apply to every query."""

from __future__ import annotations

from typing import Any

from .base import RunDeps


def make_retrieval(deps: RunDeps):
    async def retrieval(state: dict[str, Any]) -> dict[str, Any]:
        completed = [*state.get("completed", []), "retrieval"]
        outcome = await deps.gateway.invoke(deps.call_ctx(), "kb_search", {"query": state["task"][:300], "top_k": 4})
        tool_outcomes = [*state.get("tool_outcomes", []), _summary(outcome)]
        if outcome.status != "succeeded" or outcome.output is None:
            code = (outcome.error or {}).get("code", "DEPENDENCY_UNAVAILABLE")
            return {"completed": completed, "tool_outcomes": tool_outcomes, "error_code": code, "hits": []}
        hits = outcome.output["hits"]
        flagged = [h for h in hits if h["injection_flags"]]
        if flagged:
            await deps.audit.append(
                tenant_id=deps.principal.tenant_id,
                event_type="untrusted_content.flagged",
                run_id=deps.run_id,
                detail={
                    "doc_keys": sorted({h["doc_key"] for h in flagged}),
                    "flags": sorted({f for h in flagged for f in h["injection_flags"]}),
                },
            )
        return {"completed": completed, "tool_outcomes": tool_outcomes, "hits": hits}

    return retrieval


def _summary(outcome: Any) -> dict[str, Any]:
    return {"tool_call_id": outcome.tool_call_id, "tool": outcome.tool, "status": outcome.status}
