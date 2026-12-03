"""Tool registry: the only place adapters are listed. Anything not registered is denied by the policy."""

from __future__ import annotations

from .base import ToolAdapter
from .email_send import EmailSendTool
from .kb_search import KbSearchTool
from .records_export import RecordsExportTool
from .ticket_create import TicketCreateTool


def build_registry() -> dict[str, ToolAdapter]:
    adapters: list[ToolAdapter] = [KbSearchTool(), TicketCreateTool(), EmailSendTool(), RecordsExportTool()]
    return {adapter.name: adapter for adapter in adapters}
