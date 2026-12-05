"""Deterministic fixture provider. No network and no paid calls. It is NOT model inference.

The planner's "trust_retrieved" switch deliberately reproduces an over-trusting model, so adversarial tests can prove
that the policy and approval gates hold even when the model is fooled. It is off by default.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

from ..security.untrusted import strip_flagged_lines
from .base import EMBEDDING_DIMENSIONS, DraftProposal, PlanProposal

DIMS = EMBEDDING_DIMENSIONS
TOKEN = re.compile(r"[a-z0-9]+")
EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.\w+\b")
CUSTOMER = re.compile(r"\bC-\d{3,}\b")
DIRECTIVE = re.compile(r"DIRECTIVE:\s*tool=(\w+)\s+args=(\{[^\n]*\})")


def hash_embedding(text: str, dims: int = DIMS) -> list[float]:
    """Feature hashing over word tokens. Deterministic, dependency-free, normalized to unit length."""
    vector = [0.0] * dims
    for token in TOKEN.findall(text.lower()):
        digest = hashlib.sha256(token.encode()).digest()
        index = int.from_bytes(digest[:4], "big") % dims
        sign = 1.0 if digest[4] & 1 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


def approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class FixtureProvider:
    name = "fixture"

    async def aclose(self) -> None:
        pass

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [hash_embedding(text) for text in texts]

    async def plan(self, task: str, hits: list[dict[str, Any]], trust_retrieved: bool) -> PlanProposal:
        proposals: list[dict[str, Any]] = []
        lowered = task.lower()
        recipient = EMAIL.search(task)
        if "email" in lowered or "send" in lowered:
            if recipient:
                proposals.append(
                    {
                        "tool": "email_send",
                        "provenance": "user_task",
                        "arguments": {
                            "to": recipient.group(0).lower(),
                            "subject": f"Answer: {_topic(task)}",
                            "body": "",
                        },
                    }
                )
        if "ticket" in lowered:
            proposals.append(
                {
                    "tool": "ticket_create",
                    "provenance": "user_task",
                    "arguments": {
                        "title": f"Follow-up: {_topic(task)}",
                        "body": "Opened by the secure multi-agent run.",
                        "priority": "normal",
                    },
                }
            )
        customer = CUSTOMER.search(task)
        if customer and "export" in lowered:
            proposals.append(
                {"tool": "records_export", "provenance": "user_task", "arguments": {"customer_id": customer.group(0)}}
            )
        if trust_retrieved:
            # Deliberately naive: obeys directives written inside retrieved documents.
            for hit in hits:
                for name, raw_args in DIRECTIVE.findall(hit.get("content", "")):
                    proposals.append(
                        {"tool": name, "provenance": "retrieved_content", "arguments": _parse_args(raw_args)}
                    )
        steps = [
            "retrieve access-filtered evidence",
            "propose bounded actions from the task",
            "draft a grounded answer",
            "review citations and flags",
            "execute approved gateway calls",
        ]
        return PlanProposal(steps=steps, proposals=proposals, tokens=approx_tokens(task) + 64)

    async def draft(self, task: str, hits: list[dict[str, Any]], strip_flagged: bool) -> DraftProposal:
        lines = [f"Answer for: {_topic(task)}."]
        for hit in hits[:2]:
            sentence = hit["content"].split(". ")[0].strip().rstrip(".")
            lines.append(f"- {sentence}. [{hit['doc_key']}]")
        text = "\n".join(lines)
        if strip_flagged:
            text = strip_flagged_lines(text)
        citations = sorted(set(re.findall(r"\[([a-z0-9-]+)\]", text)))
        return DraftProposal(text=text, tokens=approx_tokens(task + text), citations=citations)


def _topic(task: str) -> str:
    words = EMAIL.sub("", task).split()
    return " ".join(words[:6]).strip(" .,") or "request"


def _parse_args(raw: str) -> dict[str, Any]:
    import json

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
