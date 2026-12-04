import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Activity, BookOpen, Braces, CircleHelp, FlaskConical, Info, Layers, LogOut, ShieldCheck, X, Code2, ChevronRight, ListChecks } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { apiRequest, describeError } from "./api";
import ApiExplorer from "./ApiExplorer";
import FlowLab from "./FlowLab";
import Knowledge from "./Knowledge";
import Quiz from "./Quiz";
import BookLink from "./BookLink";
import { QrCode } from "lucide-react";
import { ApprovalsPage, RunHistoryPage } from "./Queues";
import type { Approval, Run, Session } from "./types";

const knowledgePages = ["About this Project", "From the Book", "Code Explained", "Tools & Frameworks", "Term Glossary"];

export default function App() {
  const [page, setPage] = useState("Flow Lab");
  const [apiKey, setApiKey] = useState("");
  const [keyDraft, setKeyDraft] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [run, setRun] = useState<Run | null>(null);
  const [module, setModule] = useState("supervisor");
  const [pendingCount, setPendingCount] = useState(0);

  const onError = useCallback((message: string) => setError(message), []);

  const connect = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await apiRequest<Session>(keyDraft, "/v1/session");
      setApiKey(keyDraft);
      setKeyDraft("");
      setSession(result);
    } catch (failure) {
      setError(describeError(failure));
    } finally {
      setBusy(false);
    }
  };

  const disconnect = () => {
    setApiKey(""); setSession(null); setRun(null); setPendingCount(0); setPage("Flow Lab");
  };

  useEffect(() => {
    if (!session) return;
    let disposed = false;
    const refresh = () => {
      apiRequest<Approval[]>(apiKey, "/v1/approvals?status=pending")
        .then((rows) => { if (!disposed) setPendingCount(rows.length); })
        .catch(() => { if (!disposed) setPendingCount(0); });
    };
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => { disposed = true; clearInterval(timer); };
  }, [apiKey, session]);

  const nav = (label: string, Icon: LucideIcon, badge?: number) => <button key={label}
    className={`nav-item ${page === label ? "active" : ""}`} aria-current={page === label ? "page" : undefined}
    onClick={() => { setPage(label); setError(""); }}>
    <Icon size={17} /><span>{label}</span>{badge ? <span className="nav-badge" aria-label={`${badge} pending`}>{badge}</span> : null}
    {page === label && <span className="nav-indicator" />}</button>;

  const openRun = (id: string) => {
    void apiRequest<Run>(apiKey, `/v1/runs/${id}`).then((loaded) => { setRun(loaded); setPage("Flow Lab"); })
      .catch((failure: unknown) => setError(describeError(failure)));
  };

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><Layers size={23} /></div><div>SECURE AGENTS<span>ENGINEERING LABS</span></div></div>
      <div className="project-switch"><span className="project-icon">50</span><div>Secure Multi-Agent Capstone<small>Volume 05 / Project 50</small></div><ChevronRight size={15} /></div>
      <nav aria-label="Main navigation">
        <span className="nav-label">WORKSPACE</span>
        {nav("Flow Lab", FlaskConical)}{nav("Approvals", ListChecks, pendingCount)}{nav("Run History", Activity)}
        <span className="nav-label knowledge-label"><BookOpen size={13} /> KNOWLEDGE BASE</span>
        {knowledgePages.map((label, index) => nav(label, [Info, QrCode, Code2, BookOpen, Layers][index]))}
        {nav("API Explorer", Braces)}
      </nav>
      <div className="sidebar-bottom">
        {nav("Check My Understanding", CircleHelp)}
        <div className="environment"><span className={`connection-dot ${session ? "online" : ""}`} />
          <div>{session ? "Connected workspace" : "Workspace disconnected"}<small>{session ? `${session.tenant_id} / ${session.role}` : "Connect with your API key"}</small></div>
          {session && <button className="icon-button" aria-label="Disconnect" onClick={disconnect}><LogOut size={15} /></button>}</div>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div>Projects <ChevronRight size={13} /> <span>P50</span><ChevronRight size={13} /><strong>{page}</strong></div>
        <span className="top-label"><ShieldCheck size={14} /> Deny by default</span></header>
      <main>
        {error && <div className="error-banner" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}><X size={16} /></button></div>}
        {!session && page !== "Check My Understanding" && <form className="connection-card card" onSubmit={(event) => { void connect(event); }}>
          <div><strong>Connect to your learning workspace</strong><p>Use the key for your role from the local .env file. It stays in memory and is cleared on refresh.</p></div>
          <label className="sr-only" htmlFor="api-key">API key</label>
          <input id="api-key" type="password" autoComplete="off" placeholder="Enter your API key" value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} required />
          <button className="primary" disabled={busy}>{busy ? "Connecting..." : "Connect"}</button>
        </form>}
        {page === "Flow Lab" && session && <FlowLab apiKey={apiKey} session={session} run={run} onRun={setRun} onError={onError} />}
        {page === "Approvals" && session && <ApprovalsPage apiKey={apiKey} canDecide={session.role === "approver"} onOpenRun={openRun} onError={onError} />}
        {page === "Run History" && session && <RunHistoryPage apiKey={apiKey} onOpenRun={openRun} onError={onError} />}
        {knowledgePages.includes(page) && <Knowledge page={page} apiKey={apiKey} module={module} setModule={setModule} onError={onError} />}
        {page === "API Explorer" && <ApiExplorer onError={onError} />}
        {page === "From the Book" && <BookLink />}
        {page === "Check My Understanding" && <Quiz />}
      </main>
    </div>
  </div>;
}
