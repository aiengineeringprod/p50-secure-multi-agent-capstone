"""Credential-to-identity mapping. Identity comes only from the API key, never from a request body."""

from __future__ import annotations

import hmac
from dataclasses import dataclass

ROLE_RANK = {"reader": 0, "operator": 1, "approver": 2}


@dataclass(frozen=True)
class Principal:
    tenant_id: str
    caller_id: str
    role: str


class AuthenticationError(Exception):
    """Missing or unknown key. The message never says which part was wrong."""


def authenticate(presented: str | None, bindings: dict[str, Principal]) -> Principal:
    if not presented:
        raise AuthenticationError
    matched: Principal | None = None
    # Compare every configured key so timing does not reveal which key prefix matched.
    for key, principal in bindings.items():
        if hmac.compare_digest(presented.encode(), key.encode()):
            matched = principal
    if matched is None:
        raise AuthenticationError
    return matched
