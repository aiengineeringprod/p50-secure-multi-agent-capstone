import { useEffect, useState } from "react";
import type { ApiOperation } from "./types";

// Lists every operation from the live spec and embeds Swagger UI served by the API at /docs.
export default function ApiExplorer({ onError }: { onError: (message: string) => void }) {
  const [operations, setOperations] = useState<ApiOperation[]>([]);
  const [filter, setFilter] = useState("");
  useEffect(() => {
    let disposed = false;
    fetch("/api/openapi.json").then(async (response) => {
      if (!response.ok) throw new Error(`OpenAPI request failed (${response.status})`);
      return response.json() as Promise<{ paths: Record<string, Record<string, { summary?: string; tags?: string[] }>> }>;
    }).then((schema) => {
      if (disposed) return;
      setOperations(Object.entries(schema.paths).flatMap(([path, methods]) =>
        Object.entries(methods).map(([method, operation]) => ({
          path, method: method.toUpperCase(), summary: operation.summary || path, tags: operation.tags ?? [],
        }))));
    }).catch((failure: unknown) => { if (!disposed) onError(failure instanceof Error ? failure.message : "OpenAPI failed"); });
    return () => { disposed = true; };
  }, [onError]);

  const shown = operations.filter((op) => `${op.method} ${op.path} ${op.summary}`.toLowerCase().includes(filter.toLowerCase()));
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P50</span>
      <h1>API Explorer</h1><p>Every operation comes from the live OpenAPI document. Swagger UI is embedded below it.</p></div>
    <label htmlFor="op-filter">Filter operations</label>
    <input id="op-filter" value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="approvals, trace, POST..." />
    <div className="card table-wrap"><table className="history"><thead><tr><th>Method</th><th>Path</th><th>Summary</th><th>Tag</th></tr></thead>
      <tbody>{shown.map((op) => <tr key={`${op.method}-${op.path}`}><td><code>{op.method}</code></td><td><code>{op.path}</code></td>
        <td>{op.summary}</td><td>{op.tags.join(", ")}</td></tr>)}</tbody></table></div>
    <iframe className="swagger-frame" title="Swagger UI for the P50 API" src="/api/docs" loading="lazy" />
  </section>;
}
