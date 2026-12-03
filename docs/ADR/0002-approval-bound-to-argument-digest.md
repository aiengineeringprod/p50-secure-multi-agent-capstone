# ADR 0002: Approvals bind to an argument digest and never auto-execute

**Status:** accepted. **Date:** 2026-12-03.

## Decision
A high-risk call creates a pending approval that stores its arguments and their SHA-256 digest. Only an approver in
the same tenant, who is not the requester, can decide it. Execution re-checks the digest and the requester's policy,
then runs at most once. Approvals expire after `APPROVAL_TTL_SECONDS`.

## Why
Between proposal and execution the arguments could be changed, by a bug or by an attacker with database access.
The digest makes that visible. Separation of duties stops a single agent-run operator from approving its own risky act.

## Consequences
- Approvers see the exact arguments that will run.
- A denied approval is terminal. A new request is needed for a new attempt.
- Tamper detection covers accidental and simple malicious edits. A database administrator can still rewrite both the arguments and the digest; the audit chain makes the change visible only if the chain is also recomputed externally (deferred).
