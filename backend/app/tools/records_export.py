"""records_export: sensitive read of one customer record. Tenant-scoped lookup. Requires human approval."""

from __future__ import annotations

from typing import Any

from ..security.redaction import mask_email
from .base import ToolAdapter, ToolContext, ToolFailure


class RecordsExportTool(ToolAdapter):
    name = "records_export"
    action_class = "read"
    description = "Export one customer record from the caller's tenant. Sensitive, so it requires approval."
    input_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["customer_id"],
        "properties": {"customer_id": {"type": "string", "pattern": "^[A-Z]-[0-9]{3,}$"}},
    }

    async def run(self, arguments: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        record = await ctx.store.customer(ctx.tenant_id, arguments["customer_id"])
        if record is None:
            raise ToolFailure("NOT_FOUND", "No customer record matches this request in the tenant.")
        open_tickets = await ctx.store.open_ticket_count(ctx.tenant_id, record["customer_id"])
        return {
            "customer_id": record["customer_id"],
            "name": record["name"],
            "plan": record["plan"],
            "email": mask_email(record["email"]),
            "open_tickets": open_tickets,
        }
