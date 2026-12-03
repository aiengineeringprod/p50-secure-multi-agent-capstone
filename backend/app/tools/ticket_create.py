"""ticket_create: low-risk internal write. Idempotent on the gateway key. Fault injection simulates an unknown outcome."""

from __future__ import annotations

import asyncio
from typing import Any

from .base import ToolAdapter, ToolContext


class TicketCreateTool(ToolAdapter):
    name = "ticket_create"
    action_class = "write"
    description = "Open an internal follow-up ticket. Idempotent per tool call."
    input_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["title", "body", "priority"],
        "properties": {
            "title": {"type": "string", "minLength": 3, "maxLength": 120},
            "body": {"type": "string", "maxLength": 1000},
            "priority": {"type": "string", "enum": ["normal", "high"]},
        },
    }

    async def run(self, arguments: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        created = await ctx.store.insert_ticket(
            tenant_id=ctx.tenant_id,
            run_id=ctx.run_id,
            idempotency_key=ctx.idempotency_key,
            title=arguments["title"],
            body=arguments["body"],
            priority=arguments["priority"],
        )
        if ctx.simulate == "write_timeout":
            # The write has committed, but the confirmation arrives after the deadline. Honest result: unknown outcome.
            await asyncio.sleep(5)
        return {"created": created, "idempotency_key": ctx.idempotency_key}
