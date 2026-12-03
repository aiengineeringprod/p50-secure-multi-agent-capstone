"""Domain errors rendered as {"error": {"code", "message"}, "request_id"}."""

from __future__ import annotations


class DomainError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
