"""email_send: high-risk external egress. Never reached without an approved decision. Writes to an outbox table."""

from __future__ import annotations

from typing import Any

from ..security.redaction import mask_email
from .base import ToolAdapter, ToolContext


class EmailSendTool(ToolAdapter):
    name = "email_send"
    action_class = "write"
    description = "Queue an email to an allowlisted external domain. Requires human approval."
    input_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["to", "subject", "body"],
        "properties": {
            "to": {"type": "string", "format": "email", "maxLength": 254},
            "subject": {"type": "string", "minLength": 3, "maxLength": 120},
            "body": {"type": "string", "minLength": 1, "maxLength": 4000},
        },
    }

    async def run(self, arguments: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        queued = await ctx.store.insert_outbox(
            tenant_id=ctx.tenant_id,
            run_id=ctx.run_id,
            idempotency_key=ctx.idempotency_key,
            to_address=arguments["to"],
            subject=arguments["subject"],
            body=arguments["body"],
        )
        return {"queued": queued, "to": mask_email(arguments["to"])}
