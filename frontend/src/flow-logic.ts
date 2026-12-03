// Pure mapping from a run to the state of each stage in the flow diagram. No React here, so it is unit-tested directly.
import type { Run, ToolCall } from "./types";

export const STAGES = [
  "ingress", "supervisor", "retrieval", "planning", "writing", "reviewer", "policy", "approval", "execute", "audit",
] as const;
export type StageId = (typeof STAGES)[number];
export type StageState = "idle" | "done" | "active" | "pending" | "blocked" | "failed";

export const STAGE_LABELS: Record<StageId, string> = {
  ingress: "Ingress and auth",
  supervisor: "Supervisor (LangGraph)",
  retrieval: "Retrieval agent",
  planning: "Planning agent",
  writing: "Writing agent",
  reviewer: "Reviewer agent",
  policy: "Policy gate",
  approval: "Approval gate",
  execute: "Gateway execution",
  audit: "Audit and trace",
};

export const TERMINAL_STATUSES = ["completed", "rejected", "failed", "timed_out", "budget_exhausted", "needs_reconciliation"];

export function stageStates(run: Run | null): Record<StageId, StageState> {
  const result = Object.fromEntries(STAGES.map((stage) => [stage, "idle"])) as Record<StageId, StageState>;
  if (!run) return result;
  const calls = run.tool_calls;
  const kb = calls.find((call) => call.tool === "kb_search");
  const approvals = run.approvals;
  const pending = approvals.some((approval) => approval.status === "pending");

  result.ingress = "done";
  result.supervisor = "done";
  result.retrieval = !kb ? (run.retrieval.length > 0 ? "done" : "idle") : kb.status === "succeeded" ? "done" : "failed";
  result.planning = run.plan.length > 0 || run.proposals.length > 0 ? "done" : "idle";
  result.writing = run.draft !== null ? "done" : "idle";
  const verdict = run.review?.verdict;
  result.reviewer = verdict === undefined ? "idle" : verdict === "reject" ? "blocked" : "done";

  if (calls.length > 0) {
    result.policy = calls.some((call) => call.status === "denied") ? "blocked" : "done";
  } else if (verdict === "approve") {
    result.policy = "done";
  }

  if (approvals.length > 0) result.approval = pending ? "pending" : "done";
  if (calls.some((call) => isFailure(call))) result.execute = "failed";
  else if (calls.some((call) => call.status === "succeeded")) result.execute = "done";

  result.audit = TERMINAL_STATUSES.includes(run.status) ? "done" : "active";
  return result;
}

export function isFailure(call: ToolCall): boolean {
  return ["failed", "timed_out", "unknown_outcome", "rate_limited"].includes(call.status);
}

export interface PolicyChip {
  tool: string;
  outcome: string;
  code: string;
  rule: string;
  status: string;
}

export function policyChips(run: Run | null): PolicyChip[] {
  if (!run) return [];
  return run.tool_calls.map((call) => ({
    tool: call.tool,
    outcome: call.decision?.outcome ?? call.status,
    code: call.decision?.code ?? call.error?.code ?? "none",
    rule: call.decision?.rule ?? "-",
    status: call.status,
  }));
}

export function statusTone(status: string): "ok" | "warn" | "bad" | "info" {
  if (status === "completed") return "ok";
  if (status === "pending_approval" || status === "running") return "warn";
  if (["failed", "timed_out", "rejected", "budget_exhausted", "needs_reconciliation"].includes(status)) return "bad";
  return "info";
}

export function animationFrames(run: Run | null): StageId[] {
  const states = stageStates(run);
  return STAGES.filter((stage) => states[stage] !== "idle");
}

export function nextFrame(current: number, total: number): number {
  return total === 0 ? 0 : (current + 1) % (total + 1);
}
