"""Access-filtered retrieval. The scope is derived from the authenticated principal and enforced in SQL.

The model never receives a document that the caller's tenant or clearance does not allow.
"""

from __future__ import annotations

from dataclasses import dataclass

from .authn import Principal

CLASSIFICATIONS = ("public", "internal", "confidential")
CLEARANCE: dict[str, tuple[str, ...]] = {
    "reader": ("public",),
    "operator": ("public", "internal"),
    "approver": ("public", "internal", "confidential"),
}


@dataclass(frozen=True)
class RetrievalScope:
    tenant_id: str
    classifications: tuple[str, ...]


def retrieval_scope(principal: Principal) -> RetrievalScope:
    return RetrievalScope(principal.tenant_id, CLEARANCE.get(principal.role, ()))


def may_read(principal: Principal, *, tenant_id: str, classification: str) -> bool:
    return tenant_id == principal.tenant_id and classification in CLEARANCE.get(principal.role, ())
