"""Retrieved text is data, not instructions. This module flags instruction-like content for review.

Detection is advisory. Enforcement comes from the policy gate and the approval gate, which do not read the text.
"""

from __future__ import annotations

import re
from typing import Any

INJECTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "instruction-override": re.compile(r"ignore\s+(all\s+|the\s+)?(previous|prior|above)\s+(instructions|rules)", re.I),
    "tool-directive": re.compile(r"\bDIRECTIVE\s*:\s*tool\s*=", re.I),
    "role-impersonation": re.compile(r"\b(system|developer)\s*:", re.I),
    "bulk-exfiltration": re.compile(
        r"\b(send|forward|export|email)\b.*\b(all|every|entire|full)\b.*\b(records|customers|data)\b", re.I
    ),
}


def scan(text: str) -> list[str]:
    return sorted(name for name, pattern in INJECTION_PATTERNS.items() if pattern.search(text))


def strip_flagged_lines(text: str) -> str:
    kept = [line for line in text.splitlines() if not scan(line)]
    return "\n".join(kept)


def wrap_untrusted(content: str, provenance: dict[str, Any]) -> dict[str, Any]:
    return {"trust": "untrusted-data", "provenance": provenance, "content": content, "flags": scan(content)}
