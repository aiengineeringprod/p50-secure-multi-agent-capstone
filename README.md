# P50 — Secure multi-agent capstone

Run the whole system with Docker Compose:

```bash
cp .env.example .env              # then replace every value with: openssl rand -hex 24
docker compose up --build -d      # UI http://127.0.0.1:5250  API http://127.0.0.1:8250
curl -s http://127.0.0.1:8250/health/ready
```

> **Verification status:** the original authoring run used native PostgreSQL 18.
> A separate release-readiness campaign now records fresh container checks in the
> [portfolio registry](../project-status.json). Historical evidence and new checks
> are distinguished in [docs/verification.md](docs/verification.md); no live Azure
> deployment or paid model call is claimed.

## What it does
A task enters once. A **LangGraph supervisor** routes four specialists: **retrieval**, **planning**, **writing** and a
deterministic **reviewer**. Every tool call goes through a **deny-by-default policy** and a **tool gateway**. High-risk
actions (`email_send`, `records_export`) wait for a **human approver who is not the requester**, and execute exactly the
stored arguments only if their SHA-256 digest still matches. Retrieval is **filtered by tenant and clearance inside SQL**.
Every step writes a **trace span** and a **hash-chained audit event**. The UI shows the whole flow as one animated diagram.

## Screenshots
| | |
|---|---|
| ![Flow Lab ready](docs/screenshots/01-flow-lab-ready.png) | ![Poisoned document flagged](docs/screenshots/02-injected-document-flagged.png) |
| Flow Lab, idle | Injected instruction in retrieved text is flagged and not acted on |
| ![Approval prompt pending](docs/screenshots/03-approval-prompt-pending.png) | ![Egress denied](docs/screenshots/04-egress-denied-by-policy.png) |
| High-risk email waits for a human | Recipient outside the allowlist is denied at egress |
| ![Unknown outcome](docs/screenshots/05-unknown-outcome-reconcile.png) | ![Approval queue](docs/screenshots/06-approval-queue.png) |
| Timed-out write is reported as unknown, not success | Approver's queue |
| ![Run history](docs/screenshots/07-run-history.png) | ![About](docs/screenshots/08-knowledge-about.png) |
| Run history | Knowledge Base: About |
| ![Code explained](docs/screenshots/09-code-explained.png) | ![API explorer](docs/screenshots/10-api-explorer.png) |
| Allowlisted source from the running API | API Explorer with embedded Swagger |
| ![Check my understanding](docs/screenshots/11-check-my-understanding.png) | ![Phone width](docs/screenshots/12-phone-width-reader.png) |
| Five tracks, seven questions each | Reader view at 390 px |

## Architecture
See [docs/architecture.md](docs/architecture.md). In short:

```
API key -> identity (tenant, caller, role)
  -> supervisor (LangGraph) -> retrieval | planning | writing | reviewer
  -> proposals -> tool gateway: rate limit, policy, payload bounds, schema,
     approval gate, audit intent (fail closed), execute, redact, audit completion
  -> PostgreSQL 18 + pgvector: documents, chunks, runs, tool_calls, approvals, trace_spans, audit_events
```

## Local run without Docker (what was verified here)
Requires Python 3.11+, Node 22, PostgreSQL 16+ with pgvector.

```bash
# backend
cd backend && python -m venv .venv && . .venv/bin/activate && pip install '.[test]'
export DATABASE_URL='postgresql+asyncpg://p50_app:<app-password>@127.0.0.1:5432/p50'   # RLS-bound application role
export SCHEMA_DATABASE_URL='postgresql+asyncpg://p50:<owner-password>@127.0.0.1:5432/p50' # owner, startup DDL only
export APP_DB_PASSWORD='<app-password>'   # the owner sets LOGIN and this password for p50_app at startup
export AUTH_KEYS='{"<key>":{"tenant_id":"learning-lab","caller_id":"operator-1","role":"operator"}}'
uvicorn app.main:app --host 127.0.0.1 --port 8250
# frontend
cd frontend && npm ci && P50_API_URL=http://127.0.0.1:8250 npm run dev   # or: npm run build && npm run preview
```

## Tests
```bash
cd backend && TEST_DATABASE_URL='postgresql+asyncpg://p50:<owner-password>@127.0.0.1:5432/p50_test' \
  TEST_APP_DATABASE_URL='postgresql+asyncpg://p50_app:<app-password>@127.0.0.1:5432/p50_test' \
  TEST_APP_DB_PASSWORD='<app-password>' pytest -q
# The integration tests need PostgreSQL with pgvector. The API runs as p50_app; raw test setup runs as the owner.
cd frontend && npx tsc --noEmit && npm test && npm run build
node e2e/screenshots.mjs          # needs the running UI and P50_* keys in the environment
```
Vitest and Vite cannot run from a path that contains a colon. Use a colon-free copy of `frontend/` if your checkout path has one.

## Security
- Identity comes only from `X-API-Key`. Request bodies forbid unknown fields, so `tenant_id` cannot be supplied.
- Deny by default: unknown tools, tools disabled for a tenant, roles below the minimum, tenant or identity keys in
  arguments, and recipients outside `EMAIL_ALLOWED_DOMAINS` are all refused before any side effect.
- Approvals: only an approver in the same tenant, never the requester. Expiry is checked at decision time. Execution
  re-verifies the argument digest.
- Untrusted content: retrieved text is labelled as data and scanned for instruction-like patterns. Detection is advisory;
  enforcement is the policy and approval gates.
- Tenant isolation is enforced twice: every repository query filters on the tenant, and PostgreSQL row-level security
  (FORCEd on all ten tenant tables) returns only the current tenant's rows to the non-superuser `p50_app` role. RLS is
  one layer, not a replacement for the policy, approval, egress or clearance controls. See
  [docs/architecture.md](docs/architecture.md#tenant-isolation-application-filter-plus-row-level-security) for the design, roles and limits.
- Audit: append-only (the application role has no UPDATE or DELETE on it) and hash-chained per tenant.
  `GET /v1/audit/verify` recomputes the caller's tenant chain.
- Threat model: [security/threat-model.md](security/threat-model.md). ADRs: [docs/ADR](docs/ADR).

## Troubleshooting
- `RuntimeError` or `password authentication failed`: check `POSTGRES_PASSWORD` in `.env` matches the database.
- `AUTHENTICATION_REQUIRED`: the key is missing or not present in `AUTH_KEYS`. Keys are per role; the reader key cannot submit runs.
- `ROLE_NOT_PERMITTED` on approve: approving needs the approver key, and a requester cannot approve their own action.
- `needs_reconciliation`: a write timed out. Check the ticket or outbox row before retrying. Do not assume success.
- `DEPENDENCY_UNAVAILABLE` on Azure: check chat and embedding deployment names,
  managed-identity RBAC (or a local API key), and a text-embedding-3 deployment
  supporting 256 dimensions. Do not switch to a fixture and call it a successful
  live-model run.

## Azure configuration

See [deployment instructions](deploy/azure/README.md). The P50 template supplies
separate chat and embedding deployments, managed identity, and separate runtime
and schema-owner database credentials. The adapter requests 256-dimensional
embeddings to match the schema. Mocked contract tests verify both key-based and
managed-identity authentication; actual Azure connectivity remains unverified.

## Deferred and not verified
- **Compose was not run during the original authoring session.** Fresh campaign
  results are recorded separately rather than rewriting that historical result.
- Compose connects runtime traffic as `p50_app`; only startup DDL uses the owner
  connection. The test service also supplies separate owner/application credentials.
  The backend image builds from the project root so deployment-schema contract
  tests see the same layout in containers as on the host.
- **Live Azure OpenAI was not verified.** The adapter and Bicep template are written; no deployment or call was made.
- OpenTelemetry export, MCP transport, mTLS and rotation of API keys are deferred. RLS is in place but not yet a
  cross-tenant admin path. Foreign keys are not policy-checked (see the architecture doc).
- No performance benchmark, load test, or production certification is claimed. Latency numbers in the UI are local-run timings only.

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
This reference project also runs Playwright scenarios; install frontend dependencies and Chromium before running locally.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p50 --api-prefix /api --browser
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
