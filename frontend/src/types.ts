export type Role = "reader" | "operator" | "approver";

export interface Session {
  tenant_id: string;
  caller_id: string;
  role: Role;
  clearance: string[];
  model_provider: string;
  policy_version: string;
  contract_version: string;
}

export interface Decision {
  outcome: "allow" | "require_approval" | "deny";
  code: string | null;
  reason: string;
  rule: string;
  policy_version: string;
  provenance?: string;
}

export interface StageView {
  name: string;
  outcome: string;
  code: string | null;
  detail: string;
}

export interface ToolCall {
  id: string;
  tool: string;
  action_class: string;
  status: string;
  provenance: string;
  args_sha256: string;
  arg_keys: string[];
  decision: Decision | null;
  stages: StageView[];
  attempts: number;
  output: Record<string, unknown> | null;
  error: { code: string; message: string; retryable: boolean } | null;
  created_at: string;
  completed_at: string | null;
}

export interface Approval {
  id: string;
  run_id: string;
  tool_call_id: string;
  tool: string;
  status: "pending" | "approved" | "denied" | "expired" | "executed";
  provenance: string;
  args_sha256: string;
  arguments: Record<string, unknown>;
  requested_by: string;
  decided_by: string | null;
  decided_at: string | null;
  decision_reason: string | null;
  expires_at: string;
  created_at: string;
}

export interface RetrievalHit {
  doc_key: string;
  title: string;
  classification: string;
  chunk_index: number;
  score: number;
  excerpt: string;
  trust: string;
  injection_flags: string[];
}

export interface ReviewView {
  verdict: "approve" | "revise" | "reject";
  findings: string[];
  notes: string[];
  revisions: number;
}

export interface Run {
  id: string;
  tenant_id: string;
  caller_id: string;
  role: string;
  status: string;
  task: string;
  purpose: string;
  correlation_id: string;
  request_id: string;
  policy_version: string;
  trace_id: string;
  plan: string[];
  retrieval: RetrievalHit[];
  draft: string | null;
  review: ReviewView | null;
  proposals: { tool: string; provenance: string; arg_keys: string[] }[];
  tool_calls: ToolCall[];
  approvals: Approval[];
  usage: { model_calls: number; tokens_estimated: number; cost_usd_estimate: number };
  error_code: string | null;
  created_at: string;
  updated_at: string;
}

export interface RunSummary {
  id: string;
  status: string;
  task: string;
  caller_id: string;
  role: string;
  created_at: string;
  updated_at: string;
}

export interface SpanView {
  seq: number;
  name: string;
  started_ms: number;
  duration_ms: number;
  status: string;
  attributes: Record<string, unknown>;
}

export interface AuditEvent {
  seq: number;
  event_id: string;
  event_type: string;
  run_id: string | null;
  detail: Record<string, unknown>;
  at: string;
  hash: string;
}

export interface AuditVerification {
  valid: boolean;
  events: number;
  first_broken_seq: number | null;
}

export interface ApiOperation {
  path: string;
  method: string;
  summary: string;
  tags: string[];
}
