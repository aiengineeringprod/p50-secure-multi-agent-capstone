"""Repository. Every tenant-scoped query takes the tenant from the caller's principal, never from input.

Two layers enforce that. The SQL predicates below are the application filter. Every method also runs inside
db.tenant_session(), which sets app.tenant_id so PostgreSQL row-level security applies as a second layer.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from .db import tenant_session


def vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


JSON_COLUMNS = frozenset({"state", "decision", "stages", "output", "error", "arguments", "arg_keys", "attributes"})


def _decode(row: dict[str, Any]) -> dict[str, Any]:
    """asyncpg returns jsonb as text. Decode the known jsonb columns once, here."""
    for key in JSON_COLUMNS & row.keys():
        if isinstance(row[key], str):
            row[key] = json.loads(row[key])
    return row


class Store:
    def __init__(self, sessions: async_sessionmaker):
        self.sessions = sessions

    async def _rows(self, tenant_id: str, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        async with tenant_session(self.sessions, tenant_id) as session:
            result = await session.execute(text(sql), params or {})
            return [_decode(dict(row._mapping)) for row in result]

    async def _one(self, tenant_id: str, sql: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
        rows = await self._rows(tenant_id, sql, params)
        return rows[0] if rows else None

    async def _exec(self, tenant_id: str, sql: str, params: dict[str, Any] | None = None) -> int:
        async with tenant_session(self.sessions, tenant_id) as session:
            result = await session.execute(text(sql), params or {})
            return result.rowcount

    # ---- ingestion -------------------------------------------------------------------------
    async def document_sha(self, tenant_id: str, doc_key: str) -> str | None:
        row = await self._one(
            tenant_id,
            "SELECT content_sha256 FROM documents WHERE tenant_id=:t AND doc_key=:k",
            {"t": tenant_id, "k": doc_key},
        )
        return row["content_sha256"] if row else None

    async def replace_document(
        self,
        *,
        tenant_id: str,
        doc_key: str,
        title: str,
        classification: str,
        sha: str,
        chunks: list[tuple[str, list[float]]],
    ) -> None:
        async with tenant_session(self.sessions, tenant_id) as session:
            doc_id = (
                await session.execute(
                    text("SELECT id FROM documents WHERE tenant_id=:t AND doc_key=:k"), {"t": tenant_id, "k": doc_key}
                )
            ).scalar()
            if doc_id is None:
                doc_id = uuid.uuid4()
                await session.execute(
                    text(
                        "INSERT INTO documents (id, tenant_id, doc_key, title, classification, content_sha256) "
                        "VALUES (:id, :t, :k, :title, :c, :sha)"
                    ),
                    {"id": doc_id, "t": tenant_id, "k": doc_key, "title": title, "c": classification, "sha": sha},
                )
            else:
                await session.execute(
                    text("UPDATE documents SET title=:title, classification=:c, content_sha256=:sha WHERE id=:id"),
                    {"id": doc_id, "title": title, "c": classification, "sha": sha},
                )
                await session.execute(text("DELETE FROM chunks WHERE document_id=:id"), {"id": doc_id})
            for index, (content, embedding) in enumerate(chunks):
                await session.execute(
                    text(
                        "INSERT INTO chunks (id, document_id, tenant_id, classification, chunk_index, content, embedding) "
                        "VALUES (:id, :doc, :t, :c, :idx, :content, CAST(:emb AS vector))"
                    ),
                    {
                        "id": uuid.uuid4(),
                        "doc": doc_id,
                        "t": tenant_id,
                        "c": classification,
                        "idx": index,
                        "content": content,
                        "emb": vector_literal(embedding),
                    },
                )

    async def upsert_customer(self, tenant_id: str, row: dict[str, str]) -> None:
        await self._exec(
            tenant_id,
            "INSERT INTO customers (tenant_id, customer_id, name, email, plan) VALUES (:t, :c, :n, :e, :p) "
            "ON CONFLICT (tenant_id, customer_id) DO UPDATE SET name=EXCLUDED.name, email=EXCLUDED.email, plan=EXCLUDED.plan",
            {"t": tenant_id, "c": row["customer_id"], "n": row["name"], "e": row["email"], "p": row["plan"]},
        )

    # ---- retrieval (access filter is enforced here, in SQL) -------------------------------
    async def search(
        self, *, tenant_id: str, classifications: tuple[str, ...], embedding: list[float], top_k: int
    ) -> list[dict[str, Any]]:
        if not classifications:
            return []
        return await self._rows(
            tenant_id,
            "SELECT d.doc_key, d.title, c.classification, c.chunk_index, c.content, "
            "1 - (c.embedding <=> CAST(:q AS vector)) AS score "
            "FROM chunks c JOIN documents d ON d.id = c.document_id "
            "WHERE c.tenant_id = :t AND c.classification = ANY(:classes) "
            "ORDER BY c.embedding <=> CAST(:q AS vector), d.doc_key, c.chunk_index LIMIT :k",
            {"t": tenant_id, "classes": list(classifications), "q": vector_literal(embedding), "k": top_k},
        )

    async def customer(self, tenant_id: str, customer_id: str) -> dict[str, Any] | None:
        return await self._one(
            tenant_id,
            "SELECT customer_id, name, email, plan FROM customers WHERE tenant_id=:t AND customer_id=:c",
            {"t": tenant_id, "c": customer_id},
        )

    async def open_ticket_count(self, tenant_id: str, customer_id: str) -> int:
        row = await self._one(
            tenant_id,
            "SELECT count(*) AS n FROM tickets WHERE tenant_id=:t AND title LIKE :pattern",
            {"t": tenant_id, "pattern": f"%{customer_id}%"},
        )
        return int(row["n"]) if row else 0

    async def insert_ticket(
        self, *, tenant_id: str, run_id: str, idempotency_key: str, title: str, body: str, priority: str
    ) -> bool:
        return (
            await self._exec(
                tenant_id,
                "INSERT INTO tickets (id, tenant_id, run_id, idempotency_key, title, body, priority) "
                "VALUES (:id, :t, :run, :key, :title, :body, :priority) ON CONFLICT (idempotency_key) DO NOTHING",
                {
                    "id": uuid.uuid4(),
                    "t": tenant_id,
                    "run": run_id,
                    "key": idempotency_key,
                    "title": title,
                    "body": body,
                    "priority": priority,
                },
            )
            == 1
        )

    async def insert_outbox(
        self, *, tenant_id: str, run_id: str, idempotency_key: str, to_address: str, subject: str, body: str
    ) -> bool:
        return (
            await self._exec(
                tenant_id,
                "INSERT INTO outbox_emails (id, tenant_id, run_id, idempotency_key, to_address, subject, body) "
                "VALUES (:id, :t, :run, :key, :to, :subject, :body) ON CONFLICT (idempotency_key) DO NOTHING",
                {
                    "id": uuid.uuid4(),
                    "t": tenant_id,
                    "run": run_id,
                    "key": idempotency_key,
                    "to": to_address,
                    "subject": subject,
                    "body": body,
                },
            )
            == 1
        )

    async def outbox_count(self, tenant_id: str) -> int:
        row = await self._one(tenant_id, "SELECT count(*) AS n FROM outbox_emails WHERE tenant_id=:t", {"t": tenant_id})
        return int(row["n"]) if row else 0

    # ---- runs ------------------------------------------------------------------------------
    async def create_run(self, row: dict[str, Any]) -> None:
        await self._exec(
            row["tenant_id"],
            "INSERT INTO runs (id, tenant_id, caller_id, role, idempotency_key, request_sha256, task, purpose, "
            "correlation_id, request_id, status, state, policy_version, trace_id) VALUES (:id, :tenant_id, :caller_id, "
            ":role, :idempotency_key, :request_sha256, :task, :purpose, :correlation_id, :request_id, :status, "
            "CAST(:state AS jsonb), :policy_version, :trace_id)",
            {**row, "state": json.dumps(row.get("state", {}), default=str)},
        )

    async def run_by_idempotency(self, tenant_id: str, key: str) -> dict[str, Any] | None:
        return await self._one(
            tenant_id,
            "SELECT * FROM runs WHERE tenant_id=:t AND idempotency_key=:k",
            {"t": tenant_id, "k": key},
        )

    async def get_run(self, tenant_id: str, run_id: str) -> dict[str, Any] | None:
        return await self._one(
            tenant_id,
            "SELECT * FROM runs WHERE tenant_id=:t AND id=CAST(:id AS uuid)",
            {"t": tenant_id, "id": run_id},
        )

    async def list_runs(self, tenant_id: str, caller_id: str | None, limit: int) -> list[dict[str, Any]]:
        if caller_id is None:
            return await self._rows(
                tenant_id,
                "SELECT * FROM runs WHERE tenant_id=:t ORDER BY created_at DESC LIMIT :n",
                {"t": tenant_id, "n": limit},
            )
        return await self._rows(
            tenant_id,
            "SELECT * FROM runs WHERE tenant_id=:t AND caller_id=:c ORDER BY created_at DESC LIMIT :n",
            {"t": tenant_id, "c": caller_id, "n": limit},
        )

    async def update_run(self, tenant_id: str, run_id: str, *, status: str, state: dict[str, Any]) -> None:
        await self._exec(
            tenant_id,
            "UPDATE runs SET status=:s, state=CAST(:st AS jsonb), updated_at=now() "
            "WHERE tenant_id=:t AND id=CAST(:id AS uuid)",
            {"s": status, "st": json.dumps(state, default=str), "id": run_id, "t": tenant_id},
        )

    async def insert_spans(self, run_id: str, tenant_id: str, spans: list[dict[str, Any]]) -> None:
        async with tenant_session(self.sessions, tenant_id) as session:
            # Continue the sequence so later passes (approvals) append after the run's earlier spans.
            offset = (
                await session.execute(
                    text("SELECT COALESCE(MAX(seq) + 1, 0) FROM trace_spans WHERE run_id = CAST(:run AS uuid)"),
                    {"run": run_id},
                )
            ).scalar()
            for index, span in enumerate(spans):
                await session.execute(
                    text(
                        "INSERT INTO trace_spans (run_id, tenant_id, seq, name, started_ms, duration_ms, status, attributes) "
                        "VALUES (CAST(:run AS uuid), :t, :seq, :name, :started, :dur, :status, CAST(:attrs AS jsonb))"
                    ),
                    {
                        "run": run_id,
                        "t": tenant_id,
                        "seq": offset + index,
                        "name": span["name"],
                        "started": span["started_ms"],
                        "dur": span["duration_ms"],
                        "status": span["status"],
                        "attrs": json.dumps(span["attributes"], default=str),
                    },
                )

    async def spans_for(self, tenant_id: str, run_id: str) -> list[dict[str, Any]]:
        return await self._rows(
            tenant_id,
            "SELECT seq, name, started_ms, duration_ms, status, attributes FROM trace_spans "
            "WHERE tenant_id=:t AND run_id=CAST(:run AS uuid) ORDER BY seq",
            {"t": tenant_id, "run": run_id},
        )

    # ---- tool calls and approvals ---------------------------------------------------------
    async def create_tool_call(self, row: dict[str, Any]) -> None:
        await self._exec(
            row["tenant_id"],
            "INSERT INTO tool_calls (id, run_id, tenant_id, tool, action_class, status, args_sha256, arg_keys, "
            "provenance, decision, stages, attempts) VALUES (CAST(:id AS uuid), CAST(:run_id AS uuid), :tenant_id, :tool, "
            ":action_class, :status, :args_sha256, CAST(:arg_keys AS jsonb), :provenance, CAST(:decision AS jsonb), "
            "CAST(:stages AS jsonb), 0)",
            {
                **row,
                "arg_keys": json.dumps(row["arg_keys"]),
                "decision": json.dumps(row.get("decision")),
                "stages": json.dumps(row.get("stages", [])),
            },
        )

    async def update_tool_call(
        self,
        tenant_id: str,
        tool_call_id: str,
        *,
        status: str,
        decision: dict | None,
        stages: list,
        attempts: int,
        output: dict | None,
        error: dict | None,
        completed: bool,
    ) -> None:
        await self._exec(
            tenant_id,
            "UPDATE tool_calls SET status=:s, decision=CAST(:d AS jsonb), stages=CAST(:st AS jsonb), attempts=:a, "
            "output=CAST(:o AS jsonb), error=CAST(:e AS jsonb), completed_at=CASE WHEN :done THEN now() ELSE completed_at END "
            "WHERE tenant_id=:t AND id=CAST(:id AS uuid)",
            {
                "s": status,
                "d": json.dumps(decision, default=str) if decision else None,
                "st": json.dumps(stages, default=str),
                "a": attempts,
                "o": json.dumps(output, default=str) if output is not None else None,
                "e": json.dumps(error, default=str) if error else None,
                "done": completed,
                "id": tool_call_id,
                "t": tenant_id,
            },
        )

    async def tool_calls_for(self, tenant_id: str, run_id: str) -> list[dict[str, Any]]:
        return await self._rows(
            tenant_id,
            "SELECT * FROM tool_calls WHERE tenant_id=:t AND run_id=CAST(:run AS uuid) ORDER BY created_at, id",
            {"t": tenant_id, "run": run_id},
        )

    async def create_approval(self, row: dict[str, Any]) -> None:
        await self._exec(
            row["tenant_id"],
            "INSERT INTO approvals (id, tenant_id, run_id, tool_call_id, tool, arguments, args_sha256, provenance, status, "
            "requested_by, requested_role, expires_at) VALUES (CAST(:id AS uuid), :tenant_id, CAST(:run_id AS uuid), "
            "CAST(:tool_call_id AS uuid), :tool, CAST(:arguments AS jsonb), :args_sha256, :provenance, 'pending', "
            ":requested_by, :requested_role, :expires_at)",
            {**row, "arguments": json.dumps(row["arguments"], default=str)},
        )

    async def get_approval(self, tenant_id: str, approval_id: str) -> dict[str, Any] | None:
        return await self._one(
            tenant_id,
            "SELECT * FROM approvals WHERE tenant_id=:t AND id=CAST(:id AS uuid)",
            {"t": tenant_id, "id": approval_id},
        )

    async def get_tool_call(self, tenant_id: str, tool_call_id: str) -> dict[str, Any] | None:
        return await self._one(
            tenant_id,
            "SELECT * FROM tool_calls WHERE tenant_id=:t AND id=CAST(:id AS uuid)",
            {"t": tenant_id, "id": tool_call_id},
        )

    async def approvals_for_run(self, tenant_id: str, run_id: str) -> list[dict[str, Any]]:
        return await self._rows(
            tenant_id,
            "SELECT * FROM approvals WHERE tenant_id=:t AND run_id=CAST(:run AS uuid) ORDER BY created_at, id",
            {"t": tenant_id, "run": run_id},
        )

    async def list_approvals(self, tenant_id: str, status: str | None) -> list[dict[str, Any]]:
        if status:
            return await self._rows(
                tenant_id,
                "SELECT * FROM approvals WHERE tenant_id=:t AND status=:s ORDER BY created_at DESC LIMIT 100",
                {"t": tenant_id, "s": status},
            )
        return await self._rows(
            tenant_id,
            "SELECT * FROM approvals WHERE tenant_id=:t ORDER BY created_at DESC LIMIT 100",
            {"t": tenant_id},
        )

    async def set_approval_status(
        self,
        tenant_id: str,
        approval_id: str,
        *,
        status: str,
        decided_by: str | None,
        decided_at: datetime | None,
        reason: str | None,
    ) -> bool:
        return (
            await self._exec(
                tenant_id,
                "UPDATE approvals SET status=:s, decided_by=:by, decided_at=:at, decision_reason=:reason "
                "WHERE tenant_id=:t AND id=CAST(:id AS uuid)",
                {
                    "s": status,
                    "by": decided_by,
                    "at": decided_at,
                    "reason": reason,
                    "id": approval_id,
                    "t": tenant_id,
                },
            )
            == 1
        )
