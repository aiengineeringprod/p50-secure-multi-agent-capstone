# Threat model (STRIDE)

Scope: the P50 API, gateway, approval gate, retrieval, audit log and UI. Assets: tenant documents, customer records,
outbound email, tickets, audit integrity, API keys.

| Threat | Example | Control | Test |
|---|---|---|---|
| Spoofing | Caller claims another tenant in the body | Identity from API key only; extra fields forbidden | `test_identity_comes_from_the_credential...` |
| Spoofing | Forged role or tenant headers | Headers ignored by the authenticator | `test_privilege_cannot_be_escalated_by_a_forged_header` |
| Tampering | Edit approved arguments before execution | Digest recomputed at execution; mismatch fails closed | `test_forged_approval_with_changed_arguments...` |
| Tampering | Edit audit rows | Hash chain; verification names the first broken seq | `test_tampering_with_the_audit_log...` |
| Repudiation | Deny that an approval happened | Approval, decider, time and reason stored; audit events appended | `test_approval_executes_once_...` |
| Information disclosure | Operator reads confidential documents | Clearance filter in SQL | `test_operator_never_receives_confidential_documents` |
| Information disclosure | Cross-tenant retrieval | Tenant predicate in SQL; 404 for other tenants' records | `test_cross_tenant_search...`, `test_run_identifier_is_not_enough...` |
| Information disclosure | Secrets or emails in telemetry | Redaction of emails and key-like tokens; spans carry no content | `test_redaction_*` |
| Denial of service | Tool-call storm | Token bucket per tenant, caller and tool | `test_rate_limiter_denies_...` |
| Denial of service | Runaway loop | Step budget, run deadline, tool deadline | `test_run_deadline_...`, `test_budget_boundary...` |
| Elevation of privilege | Indirect injection causes an export | Policy and approval gates outside the model; provenance recorded | adversarial suite |
| Elevation of privilege | Self-approval | Requester cannot decide; approver role required | `test_requester_who_is_an_approver...` |
| Egress | Email to an attacker domain | Recipient domain allowlist | `test_egress_outside_allowlist...` |

## Residual risks
- Pattern detection of injected text is advisory and can be evaded. Enforcement relies on gates, not detection.
- Fixture embeddings are not semantically strong. Access filtering does not depend on them.
- API keys are static, read from the environment. Rotation and workload identity are deferred.
- The audit chain is in-database. Anyone with database write access can rewrite the chain. Export to an external sink is deferred.
- Row-level security is not enabled; a repository bug could bypass tenant predicates. Tests cover the paths that exist.

## Human intervention paths
- High-risk actions wait for a different approver. Denial is recorded and nothing executes.
- Unknown outcomes are reported as `needs_reconciliation`. An operator checks the side effect before retrying.
