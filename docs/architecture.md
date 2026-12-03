# Architecture

```mermaid
flowchart LR
  U[Client / UI] -->|X-API-Key| A[FastAPI /v1]
  A --> S[Supervisor node<br/>LangGraph]
  S --> R[Retrieval agent]
  S --> P[Planning agent]
  S --> W[Writing agent]
  S --> V[Reviewer agent]
  S --> X[Actions node]
  R -->|kb_search| G[Tool gateway]
  X -->|proposals| G
  G --> POL[Policy engine]
  G --> APP[Approval gate]
  G --> AUD[(Audit chain)]
  G --> T1[kb_search] & T2[ticket_create] & T3[email_send] & T4[records_export]
  T1 --> DB[(PostgreSQL + pgvector)]
  T2 --> DB
  T3 --> DB
  T4 --> DB
```

## Request lifecycle
1. **Ingress.** The `X-API-Key` maps to tenant, caller and role. Body fields outside the contract are rejected with 422.
2. **Supervisor.** `graph/routing.py` picks the next node from state: retrieval, planning, writing, reviewer, actions, or finish.
   The step budget (`MAX_STEPS`) and the run deadline bound the loop.
3. **Specialists.** Each agent is one file. Retrieval, planning and actions call the gateway. The writer and reviewer
   do not call tools. The reviewer is deterministic.
4. **Gateway.** Rate limit, then intent record, then policy (deny by default), payload bounds, schema validation,
   approval gate for high-risk calls, audit intent (fail closed), execution with deadline, bounded retries for transient
   reads, unknown outcome for timed-out writes, redaction, audit completion.
5. **Approval.** A pending approval stores the exact arguments and their digest. A different approver decides within
   the TTL. Approval runs the gateway again with the requester's own policy context.
6. **Evidence.** The run stores a plan, access-filtered excerpts, a draft, a review verdict, tool-call stages and
   spans. The audit chain records every decision.

## Data
| Table | Purpose |
|---|---|
| `documents`, `chunks` | Tenant-scoped corpus with classification and `vector(256)` embeddings |
| `customers` | Tenant-scoped records for the sensitive export tool |
| `runs` | Run state with idempotency key and request digest |
| `tool_calls` | Gateway record: decision, stages, attempts, outcome |
| `approvals` | Pending and settled approvals bound to argument digests |
| `trace_spans` | Timed spans per run; no content |
| `audit_events` | Hash-chained, append-only events |
| `outbox_emails`, `tickets` | Side effects, idempotent per tool call |

## Ingestion
`fixtures/corpus.json` goes through load, paragraph chunking, deterministic hashing embeddings (or Azure embeddings when
configured), and an upsert keyed by `(tenant, doc_key)`. Re-ingesting an unchanged document is skipped by content hash.

## Tenant isolation: application filter plus row-level security
Tenant isolation has two layers. Neither replaces the other.

1. **Application layer (primary).** Every repository query filters on `tenant_id`, taken from the authenticated principal.
   The tenant never comes from a request body or from model output.
2. **Database layer (defence in depth).** PostgreSQL row-level security (RLS) on the ten tables that carry `tenant_id`:
   `documents`, `chunks`, `customers`, `runs`, `tool_calls`, `approvals`, `trace_spans`, `audit_events`,
   `outbox_emails`, `tickets`. A query that forgets the filter still sees only the current tenant's rows.

### How the policy works
- `schema.sql` (identical to `deploy/init.sql`) runs `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` on each
  table. The policy `tenant_isolation` is `USING` and `WITH CHECK` on
  `tenant_id = current_setting('app.tenant_id', true)`.
- `FORCE` makes the table owner subject to the policy too. Only a superuser or a `BYPASSRLS` role skips it.
- With the setting unset, `current_setting(..., true)` is NULL and the policy matches no rows. An insert for another
  tenant fails with a row-level security error.
- `backend/app/db.py` `tenant_session(sessions, tenant_id)` is the only code that sets the tenant. It opens one
  transaction and runs `SELECT set_config('app.tenant_id', :t, true)` first. The `true` flag makes the setting
  transaction-local, so a pooled connection cannot carry one request's tenant into the next. An empty tenant raises.
- Every `Store` and `AuditLog` method runs inside `tenant_session`. Methods that used to address a row by id alone
  (`update_run`, `update_tool_call`, `set_approval_status`) now also take the tenant.
- The audit hash chain is **per tenant**. A tenant's session can see only its own events, so a single global chain
  could not be verified by the application. `GET /v1/audit/verify` verifies the caller's tenant chain.

### Roles
| Role | Connection | Attributes | Used for |
|---|---|---|---|
| Owner (for example `p50`) | `SCHEMA_DATABASE_URL` | owns the tables | `CREATE ... IF NOT EXISTS`, policies and grants at startup. Never used for requests. |
| `p50_app` | `DATABASE_URL` | `NOSUPERUSER NOBYPASSRLS NOINHERIT`, `NOLOGIN` until a password is set | All API traffic |

Startup order: `apply_schema` runs as the owner. It creates `p50_app` if missing, creates the policies, and grants
`SELECT, INSERT, UPDATE, DELETE` on the tables and usage on the sequences. `REVOKE UPDATE, DELETE ON audit_events` makes
the audit log append-only at the privilege layer as well. If `APP_DB_PASSWORD` is set, the owner runs
`ALTER ROLE p50_app LOGIN PASSWORD ...`, built with `format('%L')` so PostgreSQL does the quoting. Then ingestion and
requests run as `p50_app`.

| Variable | Meaning |
|---|---|
| `DATABASE_URL` | application URL, as `p50_app` |
| `SCHEMA_DATABASE_URL` | owner URL, used only at startup. Empty means `DATABASE_URL` |
| `APP_DB_PASSWORD` | password for `p50_app`, set by the owner at startup. Empty leaves the role unchanged |

The native integration tests run this way: the API connects as `p50_app`, and raw test setup and tamper checks use an
owner-role sessionmaker (`app.state.owner_sessions`). Compose has **not** been switched to this split yet (see the
runbook in the README).

### Limits of RLS
- **One layer.** RLS does not replace the policy engine, the approval gate, the egress allowlist, the clearance filter,
  untrusted-content handling or input validation. Clearance (`classification`) is not in the RLS policy; it stays in
  the retrieval SQL.
- **The owner is powerful.** The owner can `ALTER TABLE ... NO FORCE` or drop policies, so RLS is only as strong as the
  separation of the owner credential from the application. Keep the owner credential out of the API's runtime
  configuration. Use it only for startup DDL via `SCHEMA_DATABASE_URL`.
- **Foreign keys are not policy-checked.** Referential-integrity checks run without RLS. A row in tenant A can name a
  `run_id` that belongs to tenant B, and the database accepts it. The repository decides which ids are valid.
- **Fail-closed for reads, fail-loud for writes.** A new query on `p50_app` without `tenant_session` returns no rows. A
  new insert for another tenant raises. `test_every_tenant_scoped_table_has_forced_rls_and_a_tenant_policy` fails when a
  table with a `tenant_id` column is missing from the tested list or lacks FORCEd RLS and the policy.
- **No cross-tenant reporting path.** Operator reports across tenants would need a separately audited role. None exists.
- **Existing databases.** The audit chain changed from one global chain to one chain per tenant. A database written
  with the old chain fails `verify` after the change. Rebuild the database or re-chain it.
- **Not verified on Azure PostgreSQL Flexible Server.** The Bicep template has not been deployed.
