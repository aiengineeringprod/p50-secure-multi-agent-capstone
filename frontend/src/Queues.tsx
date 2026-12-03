import { useEffect, useState } from "react";
import { apiRequest, describeError } from "./api";
import { Badge } from "./FlowLab";
import type { Approval, RunSummary } from "./types";

export function ApprovalsPage({ apiKey, canDecide, onOpenRun, onError }: {
  apiKey: string; canDecide: boolean; onOpenRun: (id: string) => void; onError: (message: string) => void;
}) {
  const [items, setItems] = useState<Approval[]>([]);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let disposed = false;
    apiRequest<Approval[]>(apiKey, "/v1/approvals").then((rows) => { if (!disposed) setItems(rows); })
      .catch((failure: unknown) => { if (!disposed) onError(describeError(failure)); });
    const timer = setInterval(() => setTick((value) => value + 1), 4000);
    return () => { disposed = true; clearInterval(timer); };
  }, [apiKey, onError, tick]);

  const decide = async (approval: Approval, decision: "approve" | "deny") => {
    try {
      await apiRequest(apiKey, `/v1/approvals/${approval.id}/decision`, { method: "POST", body: { decision, reason: "Decided in the approval queue" } });
      setTick((value) => value + 1);
    } catch (failure) { onError(describeError(failure)); }
  };

  return <section className="fade-in">
    <div className="page-title"><div><span className="eyebrow">WORKSPACE</span><h1>Approval queue</h1>
      <p>Every high-risk action in this tenant, newest first. Requesters cannot approve their own actions.</p></div></div>
    {items.length === 0 && <div className="card empty"><h3>Nothing waiting.</h3><p>High-risk actions appear here when a run proposes them.</p></div>}
    <div className="question-list">{items.map((approval) => <article className="card" key={approval.id}>
      <div className="card-heading"><div><span className="eyebrow">{approval.tool}</span><h2>{approval.status === "pending" ? "Awaiting a human" : `Already ${approval.status}`}</h2></div>
        <Badge status={approval.status === "pending" ? "pending_approval" : approval.status} /></div>
      <pre className="arguments">{JSON.stringify(approval.arguments, null, 2)}</pre>
      <p className="muted small">Requested by {approval.requested_by} for run <button className="link" onClick={() => onOpenRun(approval.run_id)}>{approval.run_id.slice(0, 8)}</button>. Provenance: {approval.provenance}.</p>
      {approval.decision_reason && <p className="small">Decision note: {approval.decision_reason}</p>}
      {approval.status === "pending" && <div className="button-row">
        <button className="primary" disabled={!canDecide} onClick={() => { void decide(approval, "approve"); }}>Approve</button>
        <button className="danger" disabled={!canDecide} onClick={() => { void decide(approval, "deny"); }}>Deny</button>
      </div>}
    </article>)}</div>
  </section>;
}

export function RunHistoryPage({ apiKey, onOpenRun, onError }: {
  apiKey: string; onOpenRun: (id: string) => void; onError: (message: string) => void;
}) {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  useEffect(() => {
    let disposed = false;
    apiRequest<RunSummary[]>(apiKey, "/v1/runs").then((rows) => { if (!disposed) setRuns(rows); })
      .catch((failure: unknown) => { if (!disposed) onError(describeError(failure)); });
    return () => { disposed = true; };
  }, [apiKey, onError]);
  return <section className="fade-in">
    <div className="page-title"><div><span className="eyebrow">WORKSPACE</span><h1>Run history</h1>
      <p>Runs you can see. Readers see their own runs; operators and approvers see the tenant.</p></div></div>
    {runs.length === 0 ? <div className="card empty"><h3>No runs yet.</h3><p>Start one from the Flow Lab.</p></div> :
      <div className="card table-wrap"><table className="history"><thead><tr><th>Run</th><th>Status</th><th>Task</th><th>Caller</th><th>Updated</th></tr></thead>
        <tbody>{runs.map((run) => <tr key={run.id}>
          <td><button className="link" onClick={() => onOpenRun(run.id)}>{run.id.slice(0, 8)}</button></td>
          <td><Badge status={run.status} /></td><td>{run.task}</td><td>{run.caller_id}</td>
          <td>{new Date(run.updated_at).toLocaleString()}</td></tr>)}</tbody></table></div>}
  </section>;
}
