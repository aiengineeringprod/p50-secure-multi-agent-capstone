"""Append-only, hash-chained audit log. Each event stores the exact payload text and the previous hash.

The chain is per tenant. Under row-level security a tenant's session can only see its own events, so the
"previous hash" of a tenant's next event must be that tenant's last event. Editing or deleting any event breaks
verification of that tenant's chain from that point onward. Cross-tenant verification needs a separate,
audited verifier role; see docs/architecture.md (row-level security).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from ..db import tenant_session

GENESIS = "0" * 64
CHAIN_LOCK_KEY = 50_050_001


def chain_hash(previous: str, payload_json: str) -> str:
    return hashlib.sha256((previous + "|" + payload_json).encode()).hexdigest()


class AuditLog:
    def __init__(self, sessions: async_sessionmaker):
        self.sessions = sessions

    async def append(self, *, tenant_id: str, event_type: str, run_id: str | None, detail: dict[str, Any]) -> str:
        event_id = str(uuid.uuid4())
        payload = {
            "event_id": event_id,
            "event_type": event_type,
            "tenant_id": tenant_id,
            "run_id": run_id,
            "detail": detail,
            "at": datetime.now(UTC).isoformat(),
        }
        payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        async with tenant_session(self.sessions, tenant_id) as session:
            await session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": CHAIN_LOCK_KEY})
            previous = (
                await session.execute(text("SELECT hash FROM audit_events ORDER BY seq DESC LIMIT 1"))
            ).scalar() or GENESIS
            await session.execute(
                text(
                    "INSERT INTO audit_events (event_id, tenant_id, run_id, event_type, payload_json, prev_hash, hash) "
                    "VALUES (:event_id, :tenant_id, :run_id, :event_type, :payload_json, :prev, :hash)"
                ),
                {
                    "event_id": event_id,
                    "tenant_id": tenant_id,
                    "run_id": run_id,
                    "event_type": event_type,
                    "payload_json": payload_json,
                    "prev": previous,
                    "hash": chain_hash(previous, payload_json),
                },
            )
        return event_id

    async def verify(self, tenant_id: str) -> dict[str, Any]:
        async with tenant_session(self.sessions, tenant_id) as session:
            rows = (
                await session.execute(text("SELECT seq, payload_json, prev_hash, hash FROM audit_events ORDER BY seq"))
            ).all()
        previous = GENESIS
        for seq, payload_json, prev_hash, digest in rows:
            if prev_hash != previous or chain_hash(prev_hash, payload_json) != digest:
                return {"valid": False, "events": len(rows), "first_broken_seq": seq}
            previous = digest
        return {"valid": True, "events": len(rows), "first_broken_seq": None}

    async def for_run(self, tenant_id: str, run_id: str) -> list[dict[str, Any]]:
        async with tenant_session(self.sessions, tenant_id) as session:
            rows = (
                await session.execute(
                    text("SELECT seq, payload_json, hash FROM audit_events WHERE run_id = :run ORDER BY seq"),
                    {"run": run_id},
                )
            ).all()
        return [{"seq": seq, "hash": digest, **json.loads(payload)} for seq, payload, digest in rows]
