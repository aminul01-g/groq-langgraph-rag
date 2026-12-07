import React, { useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, Circle, Database, KeyRound, MessageSquare, ScrollText } from "lucide-react";
import { get } from "../api";
import { Badge, EmptyState, Skeleton, statusTone } from "../components/ui";
import { fmtDateShort, type PageProps } from "../types";

export default function OverviewPage({ workspaceId, navigate }: PageProps) {
  const [loading, setLoading] = useState(true);
  const [kbs, setKbs] = useState<any[]>([]);
  const [providers, setProviders] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [docs, setDocs] = useState<any[]>([]);
  const [traces, setTraces] = useState<any[]>([]);
  const [usage, setUsage] = useState<any>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError("");
      try {
        const [kbRows, providerRows, modelRows, traceRows, usageData] = await Promise.all([
          get(`/api/v1/workspaces/${workspaceId}/knowledge-bases`),
          get(`/api/v1/workspaces/${workspaceId}/providers`),
          get(`/api/v1/workspaces/${workspaceId}/models`),
          get(`/api/v1/workspaces/${workspaceId}/traces?limit=8`),
          get(`/api/v1/workspaces/${workspaceId}/usage`),
        ]);
        if (cancelled) return;
        setKbs(kbRows);
        setProviders(providerRows);
        setModels(modelRows);
        setTraces(traceRows);
        setUsage(usageData);
        const allDocs: any[] = [];
        for (const kb of kbRows) {
          try {
            const rows = await get(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${kb.id}/documents`);
            allDocs.push(...rows);
          } catch {
            /* a KB without read access simply contributes no docs here */
          }
        }
        if (!cancelled) setDocs(allDocs);
      } catch (err: any) {
        if (!cancelled) setError(err?.message || "Failed to load overview");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [workspaceId]);

  if (loading) return <Skeleton rows={6} />;

  const readyDocs = docs.filter((d) => d.status === "ready").length;
  const hasChatModel = models.some((m) => m.role === "chat" && m.enabled);
  const hasEmbeddingModel = models.some((m) => m.role === "embedding" && m.enabled);
  const steps = [
    { label: "Connect an AI provider", done: providers.length > 0, page: "providers", hint: providers.length ? `${providers.length} configured` : "Add your own keys, or use the seeded mock" },
    { label: "Select chat & embedding models", done: hasChatModel && hasEmbeddingModel, page: "providers", hint: `${models.length} models registered` },
    { label: "Create a knowledge base", done: kbs.length > 0, page: "knowledge", hint: kbs.length ? `${kbs.length} knowledge base(s)` : "Organise documents per topic" },
    { label: "Ingest documents", done: readyDocs > 0, page: "knowledge", hint: docs.length ? `${readyDocs}/${docs.length} ready` : "PDF, DOCX, MD, CSV, JSON, HTML, ZIP or URL" },
    { label: "Ask a grounded question", done: traces.length > 0, page: "chat", hint: traces.length ? `${traces.length} recent execution(s)` : "Citations point at real chunks" },
  ];

  return (
    <div className="stack">
      {error && <div className="alert alert-error">{error}</div>}
      <div className="grid grid-4">
        <div className="card stat-card"><div className="stat-value">{providers.length}</div><div className="stat-label"><KeyRound size={14} /> Providers</div></div>
        <div className="card stat-card"><div className="stat-value">{kbs.length}</div><div className="stat-label"><Database size={14} /> Knowledge bases</div></div>
        <div className="card stat-card"><div className="stat-value">{docs.length}</div><div className="stat-label"><BookLikeIcon /> Documents ({readyDocs} ready)</div></div>
        <div className="card stat-card"><div className="stat-value">{usage?.total?.tokens ?? 0}</div><div className="stat-label"><MessageSquare size={14} /> Tokens recorded (local estimate)</div></div>
      </div>

      <div className="grid grid-2">
        <section className="card">
          <h3>Getting started</h3>
          <div className="stack" style={{ gap: 8 }}>
            {steps.map((step) => (
              <div key={step.label} className="row">
                {step.done ? <CheckCircle2 size={18} color="var(--success)" /> : <Circle size={18} color="var(--text-muted)" />}
                <span style={{ fontWeight: step.done ? 400 : 600 }}>{step.label}</span>
                <span className="muted small">{step.hint}</span>
                <span className="spacer" />
                {!step.done && (
                  <button className="btn btn-sm" onClick={() => navigate(step.page)}>
                    Open <ArrowRight size={14} />
                  </button>
                )}
              </div>
            ))}
          </div>
        </section>
        <section className="card">
          <h3>Recent activity</h3>
          {traces.length === 0 ? (
            <EmptyState title="No executions yet" hint="Ask a question in the chat workspace and the full retrieval trace will appear here." action={<button className="btn btn-primary" onClick={() => navigate("chat")}>Open chat</button>} />
          ) : (
            <div className="table-wrap">
              <table className="data table-fixed">
                <colgroup><col style={{ width: "44%" }} /><col style={{ width: "22%" }} /><col style={{ width: "20%" }} /><col style={{ width: "14%" }} /></colgroup>
                <thead><tr><th>Query</th><th>Kind</th><th>Result</th><th>When</th></tr></thead>
                <tbody>
                  {traces.map((t) => (
                    <tr key={t.id}>
                      <td>{t.query.slice(0, 60)}</td>
                      <td><Badge>{t.kind}</Badge></td>
                      <td>{t.abstained ? <Badge tone="warning">abstained</Badge> : <Badge tone="success">answered</Badge>}</td>
                      <td className="muted small">{fmtDateShort(t.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      <section className="card">
        <h3><ScrollText size={16} /> Models</h3>
        {models.length === 0 ? (
          <p className="muted">No models yet. Connect a provider, then discover or add models.</p>
        ) : (
          <div className="row-wrap">
            {models.map((m) => (
              <span key={m.id} className="badge">
                {m.display_name || m.model_id} · {m.role}{m.is_default ? " · default" : ""}{m.enabled ? "" : " · disabled"}
              </span>
            ))}
          </div>
        )}
        <div className="row-actions">
          <button className="btn btn-sm" onClick={() => navigate("providers")}>Manage providers</button>
          <button className="btn btn-sm" onClick={() => navigate("knowledge")}>Manage documents</button>
          <button className="btn btn-sm" onClick={() => navigate("evaluations")}>Open evaluation lab</button>
          <span className="muted small">Document status: {docs.length ? docs.map((d) => d.status).filter((s, i, a) => a.indexOf(s) === i).join(", ") : "none"}</span>
          {docs.length > 0 && <Badge tone={statusTone(docs[0].status)}>{docs[0].status}</Badge>}
        </div>
      </section>
    </div>
  );
}

function BookLikeIcon() {
  return <span aria-hidden="true">▤</span>;
}
