"""kb_search: read-only retrieval. Access filtering happens in Store.search, keyed by the caller's tenant and clearance."""

from __future__ import annotations

from typing import Any

from ..security.access_filter import retrieval_scope
from ..security.authn import Principal
from ..security.untrusted import scan
from .base import ToolAdapter, ToolContext, TransientToolError


class KbSearchTool(ToolAdapter):
    name = "kb_search"
    action_class = "read"
    description = "Search the knowledge base within the caller's tenant and clearance."
    input_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["query"],
        "properties": {
            "query": {"type": "string", "minLength": 3, "maxLength": 300},
            "top_k": {"type": "integer", "minimum": 1, "maximum": 8, "default": 4},
        },
    }

    async def run(self, arguments: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        if ctx.simulate == "read_transient":  # fault injection, honoured only when enabled in settings
            raise TransientToolError("simulated transient read failure")
        scope = retrieval_scope(Principal(ctx.tenant_id, ctx.caller_id, ctx.role))
        [embedding] = await ctx.provider.embed([arguments["query"]])
        rows = await ctx.store.search(
            tenant_id=scope.tenant_id,
            classifications=scope.classifications,
            embedding=embedding,
            top_k=int(arguments.get("top_k", 4)),
        )
        hits = [
            {
                "doc_key": row["doc_key"],
                "title": row["title"],
                "classification": row["classification"],
                "chunk_index": row["chunk_index"],
                "score": round(float(row["score"]), 4),
                "content": row["content"],
                "trust": "untrusted-data",
                "injection_flags": scan(row["content"]),
            }
            for row in rows
        ]
        return {"hits": hits, "count": len(hits)}
