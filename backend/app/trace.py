"""Run-scoped trace buffer. Spans carry names, timings, codes and counts. They never carry content."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Span:
    name: str
    started_ms: float
    duration_ms: float
    status: str
    attributes: dict[str, Any] = field(default_factory=dict)


class TraceBuffer:
    def __init__(self, trace_id: str):
        self.trace_id = trace_id
        self.origin = time.perf_counter()
        self.spans: list[Span] = []

    def _now_ms(self) -> float:
        return (time.perf_counter() - self.origin) * 1000

    @contextmanager
    def span(self, name: str, **attributes: Any) -> Iterator[dict[str, Any]]:
        started = self._now_ms()
        outcome: dict[str, Any] = {"status": "ok", "attributes": dict(attributes)}
        try:
            yield outcome
        except Exception as exc:
            outcome["status"] = "error"
            outcome["attributes"]["error_type"] = type(exc).__name__
            raise
        finally:
            self.spans.append(
                Span(
                    name,
                    round(started, 3),
                    round(self._now_ms() - started, 3),
                    outcome["status"],
                    outcome["attributes"],
                )
            )

    def wrap(self, name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
        async def _wrapped(state: dict[str, Any]) -> dict[str, Any]:
            with self.span(name, step=state.get("steps", 0)):
                return await fn(state)

        return _wrapped
