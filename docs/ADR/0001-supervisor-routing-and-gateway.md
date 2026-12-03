# ADR 0001: Supervisor routing and a single gateway

**Status:** accepted. **Date:** 2026-12-03.

## Decision
A LangGraph supervisor owns handoffs and the step budget. Specialists return to the supervisor. Routing is a pure
function over state. Every tool call, including retrieval, passes one gateway pipeline.

## Why
Routing as code gives repeatable tests for each stop condition. One gateway means one place to enforce policy, approval
and audit. Specialists that call tools directly would bypass these checks.

## Consequences
- The supervisor and gateway are the central modules. Changes to them need the adversarial suite.
- LangGraph is a dependency for orchestration only. Policy never depends on the graph library.
