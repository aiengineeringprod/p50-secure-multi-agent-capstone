"""Prometheus metrics. Labels are bounded (tool names, codes, statuses). No tenant or content labels."""

from prometheus_client import Counter, Histogram

RUNS = Counter("p50_runs_total", "Runs by final status", ["status"])
TOOL_CALLS = Counter("p50_tool_calls_total", "Gateway tool calls by status", ["tool", "status"])
POLICY_DECISIONS = Counter("p50_policy_decisions_total", "Policy decisions", ["outcome", "code"])
APPROVALS = Counter("p50_approvals_total", "Approval decisions", ["decision"])
RUN_SECONDS = Histogram("p50_run_seconds", "End-to-end run latency in seconds")
TOOL_SECONDS = Histogram("p50_tool_seconds", "Tool execution latency in seconds", ["tool"])
