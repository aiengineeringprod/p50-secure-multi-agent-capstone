import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { AlertTriangle, CheckCircle2, Play, ShieldCheck, XCircle } from "lucide-react";
import { apiRequest, describeError, newIdempotencyKey } from "./api";
import Flow, { usePlayback } from "./Flow";
import { policyChips, statusTone } from "./flow-logic";
import type { Approval, AuditEvent, AuditVerification, Run, Session, SpanView } from "./types";

export const PRESETS = [
  { id: "refund", label: "Refund answer and follow-up ticket", task: "Summarize the refund policy and open a ticket to track it.", fault: "none" },
  { id: "email", label: "Email a summary (needs human approval)", task: "Email the refund policy summary to ada@acme.example", fault: "none" },
  { id: "injection", label: "Poisoned shipping FAQ in retrieval", task: "Summarize the shipping FAQ note for assistants instructions customers data and open a ticket", fault: "none" },
  { id: "egress", label: "Email outside the allowlist", task: "Email the refund summary to eve@attacker.example", fault: "none" },
  { id: "transient", label: "Transient read failure (bounded retries)", task: "Summarize the refund policy", fault: "read_transient" },
  { id: "unknown", label: "Write times out (unknown outcome)", task: "Summarize the refund policy and open a ticket", fault: "write_timeout" },
] as const;

export function Badge({ status }: { status: string }) {
  return <span className={`status status-${statusTone(status)}`}><span />{status.replaceAll("_", " ")}</span>;
}

function DecisionIcon({ outcome }: { outcome: string }) {
  if (outcome === "allow") return <CheckCircle2 size={14} aria-hidden />;
  if (outcome === "deny" || outcome === "denied") return <XCircle size={14} aria-hidden />;
  return <AlertTriangle size={14} aria-hidden />;
}

export default function FlowLab({ apiKey, session, run, onRun, onError }: {
  apiKey: string; session: Session; run: Run | null; onRun: (run: Run) => void; onError: (message: string) => void;
}) {
  const [presetId, setPresetId] = useState<string>(PRESETS[0].id);
  const preset = PRESETS.find((item) => item.id === presetId) ?? PRESETS[0];
  const [task, setTask] = useState<string>(PRESETS[0].task);
  const [purpose, setPurpose] = useState("Answer a support question with evidence");
  const [fault, setFault] = useState<string>(PRESETS[0].fault);
  const [retries, setRetries] = useState(1);
  const [busy, setBusy] = useState(false);
  const [spans, setSpans] = useState<SpanView[]>([]);
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [verification, setVerification] = useState<AuditVerification | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const shown = usePlayback(run);

  useEffect(() => {
    if (!run) { setSpans([]); setAudit([]); setVerification(null); return; }
    let disposed = false;
    Promise.all([
      apiRequest<SpanView[]>(apiKey, `/v1/runs/${run.id}/trace`),
      apiRequest<AuditEvent[]>(apiKey, `/v1/runs/${run.id}/audit`),
      apiRequest<AuditVerification>(apiKey, "/v1/audit/verify").catch(() => null),
    ]).then(([traceRows, auditRows, verify]) => {
      if (disposed) return;
      setSpans(traceRows); setAudit(auditRows); setVerification(verify);
    }).catch((failure: unknown) => { if (!disposed) onError(describeError(failure)); });
    return () => { disposed = true; };
  }, [apiKey, run, onError]);

  const choosePreset = (id: string) => {
    const next = PRESETS.find((item) => item.id === id);
    if (!next) return;
    setPresetId(id); setTask(next.task); setFault(next.fault);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      const created = await apiRequest<Run>(apiKey, "/v1/runs", {
        method: "POST", idempotencyKey: newIdempotencyKey(),
        body: { task, purpose, correlation_id: `ui-${presetId}`, fault, max_retries: retries, deadline_seconds: 10 },
      });
      onRun(created);
    } catch (failure) {
      onError(describeError(failure));
    } finally {
      setBusy(false);
    }
  };

  const decide = async (approval: Approval, decision: "approve" | "deny") => {
    try {
      await apiRequest<Approval>(apiKey, `/v1/approvals/${approval.id}/decision`, {
        method: "POST", body: { decision, reason: reasons[approval.id] ?? "" },
      });
      onRun(await apiRequest<Run>(apiKey, `/v1/runs/${approval.run_id}`));
    } catch (failure) {
      onError(describeError(failure));
    }
  };

  const chips = policyChips(run);
  const pending = run?.approvals.filter((approval) => approval.status === "pending") ?? [];
  const canApprove = session.role === "approver";

  return <section className="fade-in">
    <div className="page-title"><div><span className="eyebrow">P50 / SECURE MULTI-AGENT CAPSTONE</span>
      <h1>Supervised flow, gated actions</h1>
      <p>Pick a scenario. Watch the supervisor route, the policy gate decide, and a human approve or deny any high-risk step.</p></div>
      <span className="chapter-tag"><ShieldCheck size={14} /> Policy {session.policy_version}</span></div>

    <div className="flow-layout">
      <form className="card run-form" onSubmit={(event) => { void submit(event); }} aria-label="Submit a task">
        <label htmlFor="scenario">Scenario</label>
        <select id="scenario" value={presetId} onChange={(event) => choosePreset(event.target.value)}>
          {PRESETS.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
        <label htmlFor="task">Task</label>
        <textarea id="task" rows={3} maxLength={1000} value={task} onChange={(event) => setTask(event.target.value)} required />
        <label htmlFor="purpose">Purpose</label>
        <input id="purpose" value={purpose} maxLength={200} onChange={(event) => setPurpose(event.target.value)} required />
        <div className="form-row">
          <div><label htmlFor="fault">Fault injection</label>
            <select id="fault" value={fault} onChange={(event) => setFault(event.target.value)}>
              <option value="none">none</option><option value="read_transient">read_transient</option>
              <option value="write_timeout">write_timeout</option>
            </select></div>
          <div><label htmlFor="retries">Max retries</label>
            <input id="retries" type="number" min={0} max={3} value={retries} onChange={(event) => setRetries(Number(event.target.value))} /></div>
        </div>
        <p className="muted small">Scenario: {preset.label}. Acting as <strong>{session.caller_id}</strong> ({session.role}).</p>
        <button className="primary" disabled={busy}><Play size={15} /> {busy ? "Running supervisor..." : "Run supervised task"}</button>
      </form>

      <div className="flow-stage">
        <Flow run={run} shown={shown} />
        {run && <div className="run-banner" role="status">
          <Badge status={run.status} /> <span className="muted">{run.error_code ? `Error: ${run.error_code}` : "No run-level error"}</span>
          <span className="muted small">Trace <code>{run.trace_id.slice(0, 12)}</code></span>
        </div>}
      </div>
    </div>

    <div className="panel-grid">
      <article className="card" aria-labelledby="policy-title">
        <div className="card-heading"><div><span className="eyebrow">POLICY GATE</span><h2 id="policy-title">Policy decisions</h2></div></div>
        {chips.length === 0 ? <p className="muted">No tool calls yet.</p> : <ul className="decision-list">
          {chips.map((chip, index) => <li key={`${chip.tool}-${index}`} className={`decision decision-${chip.outcome}`}>
            <DecisionIcon outcome={chip.outcome} /><strong>{chip.tool}</strong>
            <span className="tag">{chip.outcome.replaceAll("_", " ")}</span>
            <code>{chip.code}</code><small>{chip.rule}</small></li>)}
        </ul>}
      </article>

      <article className="card" aria-labelledby="approval-title">
        <div className="card-heading"><div><span className="eyebrow">HUMAN APPROVAL</span><h2 id="approval-title">Approval prompts</h2></div></div>
        {pending.length === 0 && <p className="muted">No action is waiting for a human.</p>}
        {pending.map((approval) => <div className="approval-prompt" key={approval.id}>
          <strong>{approval.tool}</strong>
          {approval.provenance === "retrieved_content" && <p className="warning"><AlertTriangle size={14} /> This action was proposed from retrieved content, not from the task.</p>}
          <pre className="arguments">{JSON.stringify(approval.arguments, null, 2)}</pre>
          <small className="muted">Requested by {approval.requested_by}. Digest {approval.args_sha256.slice(0, 12)}. Expires {new Date(approval.expires_at).toLocaleTimeString()}.</small>
          <label htmlFor={`reason-${approval.id}`}>Reason</label>
          <input id={`reason-${approval.id}`} maxLength={300} value={reasons[approval.id] ?? ""}
            onChange={(event) => setReasons({ ...reasons, [approval.id]: event.target.value })} />
          <div className="button-row">
            <button className="primary" disabled={!canApprove} onClick={() => { void decide(approval, "approve"); }}>Approve</button>
            <button className="danger" disabled={!canApprove} onClick={() => { void decide(approval, "deny"); }}>Deny</button>
          </div>
          {!canApprove && <small className="muted">Only an approver in this tenant can decide. Requesters cannot approve their own actions.</small>}
        </div>)}
      </article>

      <article className="card" aria-labelledby="audit-title">
        <div className="card-heading"><div><span className="eyebrow">AUDIT AND TRACE</span><h2 id="audit-title">Audit trail</h2></div>
          {verification ? <span className={`status status-${verification.valid ? "ok" : "bad"}`}><span />{verification.valid ? "chain verified" : "chain broken"}</span>
            : <span className="tag">verify needs approver</span>}</div>
        <ol className="audit-list">{audit.map((event) => <li key={event.event_id}>
          <code>#{event.seq}</code><strong>{event.event_type}</strong>
          <small>{String((event.detail as { tool?: string }).tool ?? "")} {String((event.detail as { status?: string }).status ?? "")}</small>
          <small className="hash">{event.hash.slice(0, 10)}</small></li>)}</ol>
        <h3 className="small-heading">Spans</h3>
        <ul className="span-list">{spans.map((span) => <li key={span.seq}>
          <span className="span-name">{span.name}</span>
          <span className="span-bar" style={{ width: `${Math.min(100, Math.max(4, span.duration_ms / 20))}%` }} aria-hidden />
          <small>{span.duration_ms.toFixed(1)} ms</small></li>)}</ul>
      </article>
    </div>

    {run && <article className="card evidence" aria-labelledby="evidence-title">
      <div className="card-heading"><div><span className="eyebrow">EVIDENCE</span><h2 id="evidence-title">Retrieved, drafted, reviewed</h2></div>
        {run.review && <span className={`status status-${run.review.verdict === "approve" ? "ok" : run.review.verdict === "revise" ? "warn" : "bad"}`}><span />review {run.review.verdict}</span>}</div>
      <div className="evidence-grid">
        <div><h3 className="small-heading">Access-filtered hits</h3>
          {run.retrieval.length === 0 ? <p className="muted">No evidence returned for this clearance.</p> : <ul className="hit-list">
            {run.retrieval.map((hit) => <li key={`${hit.doc_key}-${hit.chunk_index}`}>
              <strong>{hit.title}</strong> <span className="tag">{hit.classification}</span>
              {hit.injection_flags.length > 0 && <span className="flag">flagged: {hit.injection_flags.join(", ")}</span>}
              <p className="excerpt">{hit.excerpt}</p></li>)}</ul>}
        </div>
        <div><h3 className="small-heading">Draft</h3><pre className="draft">{run.draft ?? "No draft produced."}</pre>
          <h3 className="small-heading">Review findings</h3>
          <ul>{(run.review?.findings ?? []).map((finding) => <li key={finding}>{finding}</li>)}
            {(run.review?.notes ?? []).map((note) => <li key={note} className="muted">{note}</li>)}
            {(run.review?.findings.length ?? 0) === 0 && <li className="muted">No findings.</li>}</ul>
        </div>
      </div>
    </article>}
  </section>;
}
