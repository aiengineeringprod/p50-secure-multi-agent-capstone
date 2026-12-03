"""Writing agent. Drafts a grounded answer. On revision it removes lines the reviewer flagged."""

from __future__ import annotations

from typing import Any

from ..providers.base import ProviderUnavailable
from ..security.redaction import redact_text
from .base import RunDeps


def make_writing(deps: RunDeps):
    async def writing(state: dict[str, Any]) -> dict[str, Any]:
        completed = [*state.get("completed", []), "writing"]
        try:
            draft = await deps.provider.draft(
                state["task"], state.get("hits", []), strip_flagged=int(state.get("revisions", 0)) > 0
            )
        except ProviderUnavailable:
            return {"completed": completed, "error_code": "DEPENDENCY_UNAVAILABLE", "draft": None}
        deps.record_model_call(draft.tokens)
        text, _ = redact_text(draft.text)
        return {"completed": completed, "draft": text}

    return writing
