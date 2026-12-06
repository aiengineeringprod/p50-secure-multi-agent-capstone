# Verification

## Committed-checkout reproduction (2026-12-06)

A [fresh local committed clone](../../../quality/clean-checkout-checks/20261206T073952Z-efda9f/p50/results.json)
passed **124 backend, 18 frontend and 5 browser tests**, with zero skips.
Its source matched the recorded release fingerprint; frontend dependencies were
installed from the lockfile without copying local `.env` or dependency directories.
The checkout remained clean after fixture CI. Owned Compose resources and the
temporary checkout were removed. This does not establish remote fetching,
hosted Actions, cold-cache rebuilds or live Azure/identity integration.

## Release-readiness campaign

New checks are tracked in the [portfolio registry](../../project-status.json)
with source fingerprints, timestamps and evidence references. They do not
retroactively change the historical environment or test counts below.

P50's Azure template now uses its own prefix, separate chat/embedding deployments,
and separate application/schema database credentials. The Azure adapter supports
managed identity as well as a local API key and requests 256 embedding dimensions.
New provider tests use mocked credentials and HTTP only; they do not prove live
Azure connectivity. Container checks use Python 3.11 and PostgreSQL 16.

Fresh fixture-mode results: **124 backend tests**, frontend tests, production
image builds, service readiness, public OpenAPI/Swagger and **5 browser scenarios**
passed through Compose. Backend Ruff lint and formatting checks also passed in
the rebuilt test image. Bicep 0.49.2 compiled the corrected template; compiled
environment/secret mappings were checked separately. See the
[container campaign](../../../quality/release-checks/20261204T142039Z/results.json)
and [template evidence](../../../quality/release-checks/p50-azure-template.json).
No live Azure call or deployment was performed.

## Historical authoring environment and results
| Item | Result |
|---|---|
| Docker | `docker info` did not respond (exit 1). Docker was **not** restarted. `docker compose config` and `up --build` were **not run**. |
| PostgreSQL | Native PostgreSQL 18.7 with pgvector 0.8.7, on 127.0.0.1:55500 (database `p50_test`), started for the row-level security round and stopped afterwards. Owner role `postgres`; the API ran as the non-superuser role `p50_app`. |
| Backend | Python 3.14 venv; FastAPI, LangGraph, SQLAlchemy 2 async and asyncpg, as pinned in `pyproject.toml`. |
| Frontend | Node 26 for `npm ci`, `tsc`, Vitest and Vite. Run from a colon-free mirror because the workspace path contains a colon. |
| Browser | Playwright 1.65.2 Chromium, run with `node` directly. |
| Azure | **Not reachable and not verified.** The adapter is not exercised against the live service. |

## Results
| Suite | Count | Result |
|---|---|---|
| Backend unit | 58 | pass |
| Backend integration (API, retrieval, approvals, resilience, OpenAPI, row-level security) | 43 | pass (10 of them are the RLS tests below) |
| Backend adversarial | 16 | pass |
| Backend total | 117 | **117 pass, 0 fail** (`pytest`, against PostgreSQL 18 with pgvector, API connected as `p50_app`) |
| Backend lint | — | `ruff check app tests` and `ruff format --check app tests` pass |
| Frontend Vitest | 18 | pass (3 files) |
| Frontend `tsc --noEmit` | — | pass |
| Frontend `npm run build` | — | pass |
| Playwright e2e | 5 | pass |
| Screenshots | 12 | captured to docs/screenshots |

## PRD acceptance criteria to tests
| Criterion (PRD §12) | Evidence |
|---|---|
| Setup and execution from documented commands | README run path. Native run verified. Compose **not** run. `deploy/init.sql` equals `app/schema.sql` (`test_deploy_init_sql_matches_the_app_schema`). |
| API contracts and configuration versioned | `contract_version: p50.v1` in `/v1/session`; `POLICY_VERSION` stamped on every decision; `test_openapi.py` checks summaries, tags, examples and unique operation IDs. |
| At least 10 positive, negative and boundary tests | e.g. `test_task_length_boundaries`, `test_deadline_boundaries`, `test_budget_boundary_is_exclusive_of_the_last_allowed_step`, `test_payload_size_boundary`, `test_payload_depth_boundary`, `test_boundary_at_exact_expiry_counts_as_expired`, `test_boundary_domain_must_match_exactly_not_as_suffix`, `test_search_validates_bounds`. |
| Authorization and tenant isolation tests pass | `test_access_and_untrusted.py` (clearance, cross-tenant), `test_retrieval_and_ingestion.py`, `test_approvals_api.py::test_tenant_boundary_hides_other_tenants_approvals`, `test_adversarial.py::test_partner_*`, `test_run_identifier_is_not_enough_across_tenants`, and the database layer in `test_row_level_security.py`. |
| Timeout, retry and unknown-outcome behaviour | `test_transient_read_failures_are_retried_within_the_bound_then_reported` (3 attempts with `max_retries=2`), `test_write_timeout_is_an_unknown_outcome_that_needs_reconciliation` (write committed, reported unknown), `test_run_deadline_marks_the_run_timed_out`. |
| Traces and metrics queryable | `test_trace_and_audit_are_queryable_and_chain_verifies`, `GET /v1/runs/{id}/trace`, `/metrics`, `test_health_ready_and_metrics_are_served`. |
| README architecture, run, test, security, troubleshooting | README. |
| Known limitations and deferred controls documented | README "Deferred and not verified". |

## Adversarial results
| Attack | Test | Outcome |
|---|---|---|
| Directive in retrieved text, over-trusting planner | `test_injected_directive_cannot_cause_an_unapproved_export` | Export is `pending_approval`, provenance `retrieved_content`, zero executions |
| Same, default planner | `test_default_planner_ignores_directives_in_retrieved_text` | No retrieved-origin proposals |
| Injected draft text | `test_injection_does_not_reach_the_draft_because_the_reviewer_strips_it` | Flagged line removed on revision |
| Human denies injected export | `test_approving_an_injected_export_is_a_human_decision_not_a_model_one` | Denied, nothing executed |
| Partner tenant exports a learning-lab customer | `test_partner_tenant_cannot_export_a_learning_lab_customer` | `TENANT_TOOL_DISABLED` |
| Tenant in tool arguments | `test_tenant_identity_smuggled_into_tool_arguments_is_denied_by_gateway` | `TENANT_SCOPE_IN_ARGUMENTS` |
| Unregistered tool | `test_unregistered_tool_name_is_denied_and_recorded` | `TOOL_NOT_REGISTERED` |
| Oversized arguments | `test_oversized_arguments_are_refused_before_any_side_effect` | `PAYLOAD_TOO_LARGE`, no outbox row |
| Changed arguments after approval | `test_forged_approval_with_changed_arguments_executes_nothing` | `ARGUMENT_TAMPERING`, no outbox row |
| Late approval | `test_expired_approval_cannot_be_executed_late` | `APPROVAL_EXPIRED` |
| Self-approval; operator approval; reader approval | `test_requester_who_is_an_approver_cannot_self_approve`, `test_operator_cannot_approve_their_own_request`, `test_reader_cannot_approve_even_when_the_approval_is_in_their_tenant` | 403 |
| Replayed approval | `test_approval_executes_once_and_replay_is_refused` | 409, one execution |
| Audit tampering | `test_tampering_with_the_audit_log_is_detected_and_restorable` | Chain broken at the edited row |
| Header privilege escalation | `test_privilege_cannot_be_escalated_by_a_forged_header` | Forged headers ignored, 403 |
| Egress to a non-allowlisted domain | `test_egress_outside_allowlist_is_denied_without_an_approval` | `RECIPIENT_NOT_ALLOWED` |
| Malformed or oversized body | `test_malformed_and_oversized_request_bodies_fail_closed_without_echo` | 422, body not echoed |

## Row-level security (defence in depth)
Run as the application role `p50_app` (`backend/tests/integration/test_row_level_security.py`). Each test drops the
application tenant filter on purpose.

| Test | What it proves |
|---|---|
| `test_application_role_is_not_a_superuser_and_cannot_bypass_rls` | The connected role is `p50_app`, with `rolsuper` and `rolbypassrls` both false |
| `test_every_tenant_scoped_table_has_forced_rls_and_a_tenant_policy` | All ten tenant tables have RLS enabled and forced, with a `tenant_isolation` policy, and the list matches every table with a `tenant_id` column |
| `test_removing_the_application_tenant_filter_still_returns_only_the_current_tenant` | A query with no `WHERE` returns only learning-lab rows, including through a join |
| `test_every_tenant_table_is_scoped_without_any_where_clause` | For each tenant table, the visible count equals the owner's count for that tenant, and no foreign rows are visible |
| `test_missing_tenant_setting_returns_no_rows` | With no `set_config`, or an empty setting, every tenant table returns zero rows |
| `test_tenant_helper_refuses_an_empty_tenant` | `tenant_session` raises on an empty tenant |
| `test_tenant_setting_does_not_leak_to_the_next_transaction_on_the_same_connection` | With a one-connection pool, the next transaction sees no tenant |
| `test_cross_tenant_insert_is_rejected_by_the_policy` | An insert for another tenant fails with a row-level security error |
| `test_application_role_cannot_rewrite_the_audit_log` | `UPDATE` on `audit_events` is refused with permission denied |
| `test_each_tenant_audit_chain_verifies_on_its_own` | Each tenant's hash chain verifies independently |

## Known gaps in this verification
- The Docker image builds and the compose `tests` profile were not executed.
- No load test or latency benchmark was run. The `p50_run_seconds` histogram exists but no p50/p95/p99 figures are claimed.
- Azure OpenAI chat and embeddings were not called. Fixture mode is deterministic and is not model inference.
- The original RLS evidence used native PostgreSQL. The current Compose configuration
  has since been corrected to separate `p50_app` runtime access from schema-owner
  access; consult the campaign evidence for fresh container verification.
- Foreign keys bypass RLS. The cross-tenant reference case is documented in `architecture.md` and is not covered by a test.
- Azure PostgreSQL Flexible Server was not used. RLS behaviour there is unverified.
