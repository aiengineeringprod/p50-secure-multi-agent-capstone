"""Argument bounds: size and nesting depth are checked before any schema or side effect."""

from __future__ import annotations

import json
from typing import Any


def _depth(value: Any, current: int = 1) -> int:
    if isinstance(value, dict):
        return max([current] + [_depth(v, current + 1) for v in value.values()])
    if isinstance(value, list):
        return max([current] + [_depth(v, current + 1) for v in value])
    return current


def check_payload(arguments: dict[str, Any], *, max_bytes: int, max_depth: int) -> str | None:
    """Return an error code when the payload is out of bounds, otherwise None."""
    encoded = json.dumps(arguments, separators=(",", ":"), default=str)
    if len(encoded.encode()) > max_bytes:
        return "PAYLOAD_TOO_LARGE"
    if _depth(arguments) > max_depth:
        return "PAYLOAD_TOO_DEEP"
    return None
