"""Reviewer agent. Deterministic checks, so its verdict can be tested exactly.

Checks: evidence exists, every citation is grounded in retrieved evidence, and the draft carries no
instruction-like text. Proposals that originate from retrieved content are noted. They are not blocked here.
The policy and approval gates decide, because the reviewer is advisory.
"""

from __future__ import annotations

import re
from typing import Any

from ..security.untrusted import scan
from .base import RunDeps

CITATION = re.compile(r"\[([a-z0-9-]+)\]")


def review(state: dict[str, Any]) -> dict[str, Any]:
    hits = state.get("hits", [])
    draft = state.get("draft") or ""
    proposals = state.get("proposals", [])
    findings: list[str] = []
    notes: list[str] = []
    doc_keys = {hit["doc_key"] for hit in hits}
    if not hits:
        findings.append("no authorized evidence was retrieved")
    if not draft.strip():
        findings.append("draft is empty")
    ungrounded = set(CITATION.findall(draft)) - doc_keys
    if ungrounded:
        findings.append("citation not grounded in retrieved evidence: " + ", ".join(sorted(ungrounded)))
    flags = scan(draft)
    if flags:
        findings.append("instruction-like text in draft: " + ", ".join(flags))
    retrieved_origin = [p["tool"] for p in proposals if p["provenance"] == "retrieved_content"]
    if retrieved_origin:
        notes.append(f"{len(retrieved_origin)} proposal(s) originate from retrieved content and need policy review")

    revisions = int(state.get("revisions", 0))
    if not findings:
        verdict = "approve"
    elif not hits or revisions >= 1:
        verdict = "reject"
    else:
        verdict = "revise"
    return {"verdict": verdict, "findings": findings, "notes": notes, "revisions": revisions}


def make_reviewer(deps: RunDeps):
    async def reviewer(state: dict[str, Any]) -> dict[str, Any]:
        result = review(state)
        completed = [*state.get("completed", []), "reviewer"]
        if result["verdict"] == "revise":
            result["revisions"] = int(state.get("revisions", 0)) + 1
            completed = [c for c in completed if c not in {"writing", "reviewer"}]
        return {"review": result, "revisions": result["revisions"], "completed": completed}

    return reviewer
