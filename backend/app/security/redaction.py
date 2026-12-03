"""Redaction for telemetry, audit details and tool output shown to callers."""

from __future__ import annotations

import re
from typing import Any

EMAIL = re.compile(r"\b([A-Za-z0-9._%+-]+)@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
SECRET = re.compile(r"\b(sk|key|token)[-_][A-Za-z0-9]{8,}\b", re.I)


def mask_email(address: str) -> str:
    local, _, domain = address.partition("@")
    return f"{local[:1]}***@{domain}"


def redact_text(value: str) -> tuple[str, int]:
    count = 0

    def _email(match: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return mask_email(match.group(0))

    def _secret(match: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return "[REDACTED]"

    redacted = SECRET.sub(_secret, EMAIL.sub(_email, value))
    return redacted, count


def redact_value(value: Any) -> tuple[Any, int]:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        total = 0
        out: dict[str, Any] = {}
        for key, item in value.items():
            out[key], count = redact_value(item)
            total += count
        return out, total
    if isinstance(value, list):
        total = 0
        items = []
        for item in value:
            cleaned, count = redact_value(item)
            items.append(cleaned)
            total += count
        return items, total
    return value, 0
