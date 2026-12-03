import { ArrowRight, BookOpen, CheckCircle2, Code2, Layers, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { apiRequest, describeError } from "./api";
import { codeModules, glossary, tools } from "./knowledge-data";

export function Architecture() {
  const steps = [["01", "Authenticate", "Key binds tenant, caller, role"], ["02", "Supervise", "LangGraph routes specialists"],
    ["03", "Gate", "Policy, schema, approval"], ["04", "Execute and audit", "Digest-bound, hash-chained"]];
  return <div className="architecture" aria-label="Authenticated input flows through supervision, gates, execution and audit">
    {steps.map(([number, title, caption], index) => <div className="arch-pair" key={number}>
      <div className={`arch-node node-${index}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
      {index < steps.length - 1 && <ArrowRight className="flow-arrow" size={18} aria-hidden />}
    </div>)}
  </div>;
}

export default function Knowledge({ page, apiKey, module, setModule, onError }: {
  page: string; apiKey: string; module: string; setModule: (module: string) => void; onError: (message: string) => void;
}) {
  const [source, setSource] = useState("");
  useEffect(() => {
    if (page !== "Code Explained" || !apiKey) return;
    let disposed = false;
    setSource("");
    apiRequest<{ source: string }>(apiKey, `/v1/code/${module}`).then((result) => {
      if (!disposed) setSource(result.source);
    }).catch((failure: unknown) => { if (!disposed) onError(describeError(failure)); });
    return () => { disposed = true; };
  }, [apiKey, module, page, onError]);

  const current = codeModules.find((item) => item.key === module) ?? codeModules[0];
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P50</span>
      <h1>{page}</h1><p>Read the controls, not only the happy path.</p></div>

    {page === "About this Project" && <>
      <article className="hero knowledge-hero"><div><span className="pill">CAPSTONE / SECURE MULTI-AGENT</span>
        <h2>Supervise the agents.<br />Gate every action.</h2>
        <p>A task enters once. A supervisor routes four specialists. Every tool call passes a deny-by-default policy, and high-risk actions wait for a different human. Every step is traced and hash-chained into an audit log.</p></div>
        <ShieldCheck size={100} strokeWidth={1} aria-hidden /></article>
      <Architecture />
      <div className="knowledge-grid">
        <article className="card"><BookOpen className="teal" /><h2>What the system does</h2>
          <p>Retrieval, planning, writing and review run as separate agents under a LangGraph supervisor. The reviewer checks grounding and flags injected text before anything is proposed for action.</p></article>
        <article className="card"><ShieldCheck className="teal" /><h2>Where authority lives</h2>
          <p>The model proposes. The policy gate decides. Retrieved text is data. Identity comes from the API key, so tenants and roles cannot be supplied in a body.</p></article>
        <article className="card"><Layers className="teal" /><h2>Access-filtered retrieval</h2>
          <p>Tenant and clearance are applied in the SQL query. A cross-tenant search returns only the caller's own tenant, and a reader never sees confidential documents.</p></article>
        <article className="card"><CheckCircle2 className="teal" /><h2>Honest limits</h2>
          <p>Fixture mode is deterministic and not model inference. Azure is an adapter that was not verified live. No production certification is claimed. Deferred controls are listed in the README.</p></article>
      </div></>}

    {page === "Code Explained" && <>
      <div className="card code-intro"><Code2 className="teal" aria-hidden /><div><h2>Read the code that is running</h2>
        <p>The API serves nine allowlisted modules from the running container. Configuration, keys and arbitrary paths are never exposed.</p></div></div>
      <div className="tabs" role="tablist" aria-label="Modules">{codeModules.map((item) =>
        <button key={item.key} role="tab" aria-selected={module === item.key} className={module === item.key ? "selected" : ""} onClick={() => setModule(item.key)}>{item.label}</button>)}</div>
      <div className="code-caption">{current.note}</div>
      <pre className="source-code"><code>{source || (apiKey ? "Loading source..." : "Connect with an API key to load source.")}</code></pre>
    </>}

    {page === "Tools & Frameworks" && <div className="tools-grid">{tools.map(([name, description, tag]) =>
      <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" aria-hidden />
        <h2>{name}</h2><p>{description}</p></article>)}</div>}

    {page === "Term Glossary" && <div className="glossary-grid">{glossary.map(([term, definition], index) =>
      <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
        <h2>{term}</h2><p>{definition}</p></article>)}</div>}
  </section>;
}
