"""Shapes run data for the API. Retrieved content is cut to excerpts before it leaves the service."""

from __future__ import annotations

from typing import Any

from .config import Settings

EXCERPT_CHARS = 240


def derive_status(base: str | None, tool_rows: list[dict[str, Any]]) -> str:
    if base:
        return base
    statuses = {row["status"] for row in tool_rows}
    if "pending_approval" in statuses:
        return "pending_approval"
    if "unknown_outcome" in statuses:
        return "needs_reconciliation"
    if statuses & {"failed", "timed_out"}:
        return "failed"
    return "completed"


def base_status(final: dict[str, Any]) -> str | None:
    code = final.get("error_code")
    if code in {"RUN_DEADLINE", "DEPENDENCY_TIMEOUT"}:
        return "timed_out"
    if code:
        return "failed"
    if final.get("route_reason") == "budget":
        return "budget_exhausted"
    if final.get("route_reason") == "reject":
        return "rejected"
    return None


def persisted_state(
    final: dict[str, Any], settings: Settings, usage: dict[str, int], base: str | None
) -> dict[str, Any]:
    hits = [
        {**{k: v for k, v in hit.items() if k != "content"}, "excerpt": str(hit.get("content", ""))[:EXCERPT_CHARS]}
        for hit in final.get("hits", [])
    ]
    return {
        "plan": list(final.get("plan", [])),
        "retrieval": hits,
        "draft": final.get("draft"),
        "review": final.get("review"),
        "proposals": [
            {"tool": p["tool"], "provenance": p["provenance"], "arg_keys": sorted(p["arguments"])}
            for p in final.get("proposals", [])
        ],
        "usage": {
            "model_calls": usage.get("model_calls", 0),
            "tokens_estimated": usage.get("tokens", 0),
            "cost_usd_estimate": round(usage.get("tokens", 0) / 1000 * settings.cost_per_1k_tokens_usd, 6),
        },
        "error_code": final.get("error_code"),
        "route_reason": final.get("route_reason"),
        "steps": final.get("steps", 0),
        "status_base": base,
    }


def run_view(
    run: dict[str, Any], tool_rows: list[dict[str, Any]], approval_rows: list[dict[str, Any]]
) -> dict[str, Any]:
    state = run.get("state") or {}
    return {
        "id": str(run["id"]),
        "tenant_id": run["tenant_id"],
        "caller_id": run["caller_id"],
        "role": run["role"],
        "status": run["status"],
        "task": run["task"],
        "purpose": run["purpose"],
        "correlation_id": run["correlation_id"],
        "request_id": run["request_id"],
        "policy_version": run["policy_version"],
        "trace_id": run["trace_id"],
        "plan": state.get("plan", []),
        "retrieval": state.get("retrieval", []),
        "draft": state.get("draft"),
        "review": state.get("review"),
        "proposals": state.get("proposals", []),
        "tool_calls": [tool_view(row) for row in tool_rows],
        "approvals": [approval_view(row) for row in approval_rows],
        "usage": state.get("usage", {"model_calls": 0, "tokens_estimated": 0, "cost_usd_estimate": 0.0}),
        "error_code": state.get("error_code"),
        "created_at": run["created_at"],
        "updated_at": run["updated_at"],
    }


def tool_view(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "tool": row["tool"],
        "action_class": row["action_class"],
        "status": row["status"],
        "provenance": row["provenance"],
        "args_sha256": row["args_sha256"],
        "arg_keys": row["arg_keys"],
        "decision": row["decision"] or None,
        "stages": row["stages"] or [],
        "attempts": row["attempts"],
        "output": row["output"],
        "error": row["error"],
        "created_at": row["created_at"],
        "completed_at": row["completed_at"],
    }


def approval_view(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "run_id": str(row["run_id"]),
        "tool_call_id": str(row["tool_call_id"]),
        "tool": row["tool"],
        "status": row["status"],
        "provenance": row["provenance"],
        "args_sha256": row["args_sha256"],
        "arguments": row["arguments"],
        "requested_by": row["requested_by"],
        "decided_by": row["decided_by"],
        "decided_at": row["decided_at"],
        "decision_reason": row["decision_reason"],
        "expires_at": row["expires_at"],
        "created_at": row["created_at"],
    }
