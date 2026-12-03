import { describe, expect, test } from "vitest";
import { animationFrames, isFailure, nextFrame, policyChips, stageStates, statusTone } from "./flow-logic";
import type { Run, ToolCall } from "./types";

function call(overrides: Partial<ToolCall>): ToolCall {
  return {
    id: "c", tool: "kb_search", action_class: "read", status: "succeeded", provenance: "user_task", args_sha256: "x",
    arg_keys: [], decision: { outcome: "allow", code: null, reason: "", rule: "R7-low-risk", policy_version: "v" },
    stages: [], attempts: 1, output: null, error: null, created_at: "", completed_at: null, ...overrides,
  };
}

function run(overrides: Partial<Run>): Run {
  return {
    id: "r", tenant_id: "learning-lab", caller_id: "operator-1", role: "operator", status: "completed", task: "t",
    purpose: "p", correlation_id: "c", request_id: "q", policy_version: "v", trace_id: "t", plan: [], retrieval: [],
    draft: null, review: null, proposals: [], tool_calls: [], approvals: [], usage: { model_calls: 0, tokens_estimated: 0, cost_usd_estimate: 0 },
    error_code: null, created_at: "", updated_at: "", ...overrides,
  };
}

describe("stageStates", () => {
  test("no run means every stage is idle except nothing", () => {
    const states = stageStates(null);
    expect(Object.values(states).every((state) => state === "idle")).toBe(true);
  });

  test("a completed run with a pending email shows the approval gate waiting", () => {
    const states = stageStates(run({
      status: "pending_approval",
      plan: ["retrieve"], draft: "Answer [refund-policy]", review: { verdict: "approve", findings: [], notes: [], revisions: 0 },
      tool_calls: [call({ tool: "email_send", status: "pending_approval", action_class: "write" })],
      approvals: [{ id: "a", run_id: "r", tool_call_id: "c", tool: "email_send", status: "pending", provenance: "user_task",
        args_sha256: "x", arguments: {}, requested_by: "op", decided_by: null, decided_at: null, decision_reason: null,
        expires_at: "", created_at: "" }],
    }));
    expect(states.approval).toBe("pending");
    expect(states.audit).toBe("active");
    expect(states.execute).toBe("idle");
  });

  test("a denied tool call blocks the policy stage", () => {
    const states = stageStates(run({ tool_calls: [call({ status: "denied", decision: { outcome: "deny", code: "RECIPIENT_NOT_ALLOWED", reason: "", rule: "R5-egress", policy_version: "v" } })] }));
    expect(states.policy).toBe("blocked");
  });

  test("a rejected review blocks the reviewer and the terminal run is audited", () => {
    const states = stageStates(run({ status: "rejected", review: { verdict: "reject", findings: ["no evidence"], notes: [], revisions: 1 } }));
    expect(states.reviewer).toBe("blocked");
    expect(states.audit).toBe("done");
  });

  test("an unknown outcome marks gateway execution as failed, not done", () => {
    const states = stageStates(run({ status: "needs_reconciliation", tool_calls: [call({ tool: "ticket_create", status: "unknown_outcome" })] }));
    expect(states.execute).toBe("failed");
  });

  test("a failed retrieval marks the retrieval agent as failed", () => {
    const states = stageStates(run({ status: "failed", tool_calls: [call({ status: "failed" })] }));
    expect(states.retrieval).toBe("failed");
  });
});

describe("helpers", () => {
  test("policy chips report the decision code for each call", () => {
    const chips = policyChips(run({ tool_calls: [call({ tool: "records_export", decision: { outcome: "require_approval", code: "APPROVAL_REQUIRED", reason: "", rule: "R6-high-risk", policy_version: "v" } })] }));
    expect(chips).toEqual([{ tool: "records_export", outcome: "require_approval", code: "APPROVAL_REQUIRED", rule: "R6-high-risk", status: "succeeded" }]);
  });

  test("status tones group outcomes for colour without relying on colour alone", () => {
    expect(statusTone("completed")).toBe("ok");
    expect(statusTone("pending_approval")).toBe("warn");
    expect(statusTone("timed_out")).toBe("bad");
  });

  test("failure detection covers every non-success terminal tool state", () => {
    expect(isFailure(call({ status: "unknown_outcome" }))).toBe(true);
    expect(isFailure(call({ status: "succeeded" }))).toBe(false);
  });

  test("animation frames list only stages that have started, in flow order", () => {
    const frames = animationFrames(run({ draft: "x", review: { verdict: "approve", findings: [], notes: [], revisions: 0 } }));
    expect(frames).toEqual(["ingress", "supervisor", "writing", "reviewer", "policy", "audit"]);
  });

  test("animation frame index wraps so the loop restarts after the last stage", () => {
    expect(nextFrame(0, 3)).toBe(1);
    expect(nextFrame(3, 3)).toBe(0);
    expect(nextFrame(0, 0)).toBe(0);
  });
});
