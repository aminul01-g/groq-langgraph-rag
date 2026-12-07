import React, { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, Copy, Play, Plus, Search, Trash2, Workflow } from "lucide-react";
import { del, get, post } from "../api";
import { Badge, EmptyState, ErrorBox, Field, Markdown, Modal, Skeleton, useConfirm } from "../components/ui";
import { fmtDate, fmtDateShort, type PageProps } from "../types";

const COMPONENT_TYPES = [
  "query_rewriter",
  "multi_query",
  "vector_search",
  "bm25_search",
  "hybrid_search",
  "metadata_filter",
  "reranker",
  "context_compressor",
  "context_builder",
  "parent_child_expander",
  "llm_generator",
  "citation_generator",
];

function JsonView({ data }: { data: any }) {
  return (
    <details className="json-view">
      <summary>View JSON</summary>
      <pre>{JSON.stringify(data, null, 2)}</pre>
    </details>
  );
}

export function PipelinesPage({ workspaceId, toast, navigate }: PageProps) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [templates, setTemplates] = useState<any[]>([]);
  const [pipelines, setPipelines] = useState<any[]>([]);
  const [kbs, setKbs] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [executions, setExecutions] = useState<any[]>([]);
  const [selected, setSelected] = useState<any>(null);
  const [runForm, setRunForm] = useState({ query: "", kb_id: "", model_id: "" });
  const [result, setResult] = useState<any>(null);
  const [newVersionText, setNewVersionText] = useState("");
  const [showVersion, setShowVersion] = useState(false);
  const [showEditor, setShowEditor] = useState(false);
  const [editorComponents, setEditorComponents] = useState<any[]>([]);
  const [newComponentType, setNewComponentType] = useState("hybrid_search");
  const { confirm, dialog } = useConfirm();

  const load = async () => {
    setLoading(true);
    try {
      const [ts, ps, kbRows, ms] = await Promise.all([
        get(`/api/v1/workspaces/${workspaceId}/pipeline-templates`),
        get(`/api/v1/workspaces/${workspaceId}/rag-pipelines`),
        get(`/api/v1/workspaces/${workspaceId}/knowledge-bases`),
        get(`/api/v1/workspaces/${workspaceId}/models`),
      ]);
      setTemplates(ts);
      setPipelines(ps);
      setKbs(kbRows);
      setModels(ms);
      if (ps.length && !selected) setSelected(ps[0]);
    } catch (err: any) {
      setError(err?.message || "Failed to load pipelines");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId]);

  useEffect(() => {
    if (selected) {
      get<any[]>(`/api/v1/workspaces/${workspaceId}/rag-pipelines/${selected.id}/executions`)
        .then(setExecutions)
        .catch(() => setExecutions([]));
      setRunForm((f) => ({ ...f, kb_id: f.kb_id || selected.kb_id || kbs[0]?.id || "" }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected?.id]);

  async function createFromTemplate(template: any) {
    const name = window.prompt("Pipeline name", template.name);
    if (!name) return;
    try {
      await post(`/api/v1/workspaces/${workspaceId}/rag-pipelines`, {
        name,
        description: template.description,
        kb_id: kbs[0]?.id || null,
        config: { template: template.key, ...template.config },
      });
      toast("Pipeline created from template");
      await load();
    } catch (err: any) {
      toast(err?.message || "Failed to create pipeline", "error");
    }
  }

  async function execute(event: React.FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setResult(null);
    try {
      const outcome = await post<any>(`/api/v1/workspaces/${workspaceId}/rag-pipelines/${selected.id}/execute`, {
        query: runForm.query,
        kb_id: runForm.kb_id || undefined,
        model_id: runForm.model_id || undefined,
      });
      setResult(outcome);
      const rows = await get<any[]>(`/api/v1/workspaces/${workspaceId}/rag-pipelines/${selected.id}/executions`);
      setExecutions(rows);
    } catch (err: any) {
      toast(err?.message || "Execution failed", "error");
    }
  }

  function openEditor() {
    if (!selected) return;
    const comps = Array.isArray(selected.config?.components) ? selected.config.components : [];
    setEditorComponents(JSON.parse(JSON.stringify(comps)));
    setShowEditor(true);
  }

  function moveComponent(index: number, direction: -1 | 1) {
    setEditorComponents((comps) => {
      const next = [...comps];
      const target = index + direction;
      if (target < 0 || target >= next.length) return comps;
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
  }

  async function saveEditorVersion(event: React.FormEvent) {
    event.preventDefault();
    if (!selected || editorComponents.length === 0) {
      toast("Add at least one component", "error");
      return;
    }
    try {
      const config = { ...(selected.config || {}), components: editorComponents };
      await post(`/api/v1/workspaces/${workspaceId}/rag-pipelines/${selected.id}/versions`, { config });
      toast("New pipeline version saved from visual editor");
      setShowEditor(false);
      await load();
    } catch (err: any) {
      toast(err?.message || "Failed to save pipeline version", "error");
    }
  }

  async function saveVersion(event: React.FormEvent) {
    event.preventDefault();
    if (!selected) return;
    try {
      const config = JSON.parse(newVersionText);
      await post(`/api/v1/workspaces/${workspaceId}/rag-pipelines/${selected.id}/versions`, { config });
      toast("New pipeline version saved");
      setShowVersion(false);
      await load();
    } catch (err: any) {
      toast(err?.message || "Invalid JSON config", "error");
    }
  }

  if (loading) return <Skeleton rows={6} />;

  return (
    <div className="stack">
      {dialog}
      <ErrorBox error={error} />
      <section className="card">
        <h3>Pipeline templates</h3>
        <div className="grid grid-3">
          {templates.map((t) => (
            <div key={t.key} className="source-card" style={{ marginBottom: 0 }}>
              <strong>{t.name}</strong>
              <p>{t.description}</p>
              <div className="row-wrap" style={{ marginTop: 6 }}>
                {(t.config?.components || []).map((c: any, i: number) => <Badge key={i}>{c.type}</Badge>)}
              </div>
              <div className="row-actions">
                <button className="btn btn-sm btn-primary" onClick={() => createFromTemplate(t)}><Plus size={14} /> Use template</button>
              </div>
            </div>
          ))}
        </div>
      </section>

      <div className="grid grid-2" style={{ alignItems: "start" }}>
        <section className="card">
          <h3>Your pipelines</h3>
          {pipelines.length === 0 ? (
            <EmptyState title="No pipelines yet" hint="Start from a template above. Every component executes through the backend — nothing here is decorative." />
          ) : (
            <div className="stack" style={{ gap: 8 }}>
              {pipelines.map((p) => (
                <div key={p.id} className="source-card" style={{ marginBottom: 0, borderColor: selected?.id === p.id ? "var(--accent)" : undefined }}>
                  <div className="row">
                    <button className="btn btn-ghost btn-sm" style={{ paddingLeft: 0, fontWeight: 700 }} onClick={() => setSelected(p)}>{p.name}</button>
                    <Badge>v{p.current_version}</Badge>
                    <span className="spacer" />
                    <button className="icon-btn" title="Duplicate" onClick={async () => { await post(`/api/v1/workspaces/${workspaceId}/rag-pipelines/${p.id}/duplicate`); toast("Pipeline duplicated"); await load(); }}><Copy size={15} /></button>
                    <button className="icon-btn danger" title="Delete" onClick={async () => {
                      if (await confirm(`Delete pipeline "${p.name}"?`)) {
                        await del(`/api/v1/workspaces/${workspaceId}/rag-pipelines/${p.id}`);
                        toast("Pipeline deleted");
                        setSelected(null);
                        await load();
                      }
                    }}><Trash2 size={15} /></button>
                  </div>
                  <p className="muted small">{p.description || "—"}</p>
                  <JsonView data={p.config} />
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="card">
          <h3>{selected ? `Execute: ${selected.name}` : "Execute a pipeline"}</h3>
          {!selected ? (
            <p className="muted">Select a pipeline to run it.</p>
          ) : (
            <>
              <form onSubmit={execute}>
                <Field label="Question">
                  <textarea required value={runForm.query} onChange={(e) => setRunForm({ ...runForm, query: e.target.value })} placeholder="What does the evidence say about…?" />
                </Field>
                <div className="form-grid">
                  <Field label="Knowledge base">
                    <select value={runForm.kb_id} onChange={(e) => setRunForm({ ...runForm, kb_id: e.target.value })}>
                      <option value="">Pipeline default</option>
                      {kbs.map((kb) => <option key={kb.id} value={kb.id}>{kb.name}</option>)}
                    </select>
                  </Field>
                  <Field label="Chat model">
                    <select value={runForm.model_id} onChange={(e) => setRunForm({ ...runForm, model_id: e.target.value })}>
                      <option value="">Default</option>
                      {models.filter((m) => m.role === "chat").map((m) => <option key={m.id} value={m.id}>{m.display_name || m.model_id}</option>)}
                    </select>
                  </Field>
                </div>
                <button className="btn btn-primary" type="submit"><Play size={15} /> Execute pipeline</button>
              </form>
              {result && (
                <div style={{ marginTop: 14 }}>
                  <div className="row-wrap">
                    {result.abstained ? <Badge tone="warning">abstained</Badge> : <Badge tone="success">answered</Badge>}
                    <span className="muted small">{result.model}</span>
                    {result.trace_id && <button className="btn btn-sm btn-ghost" onClick={() => navigate("traces")}>Inspect trace {result.trace_id.slice(0, 8)}…</button>}
                  </div>
                  <div style={{ marginTop: 8 }}><Markdown text={result.answer} /></div>
                  <JsonView data={{ hits: result.hits, citations: result.citations, timings_ms: result.timings_ms, stages: result.stages }} />
                </div>
              )}
              <div className="row-actions">
                <button className="btn btn-sm" onClick={() => { setNewVersionText(JSON.stringify(selected.config || {}, null, 2)); setShowVersion(true); }}>Save new version (JSON)</button>
                <button className="btn btn-sm btn-primary" onClick={openEditor}><Workflow size={14} /> Edit components visually</button>
              </div>
              <h3 style={{ marginTop: 16 }}>Execution history</h3>
              {executions.length === 0 ? <p className="muted small">No executions yet.</p> : executions.map((e) => (
                <div key={e.id} className="row" style={{ padding: "6px 0", borderBottom: "1px solid var(--border)" }}>
                  <Badge tone={e.status === "completed" ? "success" : "danger"}>{e.status}</Badge>
                  <span className="small">{e.query.slice(0, 70)}</span>
                  <span className="muted small">{fmtDate(e.created_at)}</span>
                </div>
              ))}
            </>
          )}
        </section>
      </div>

      {showEditor && selected && (
        <Modal title={`Pipeline components — ${selected.name}`} onClose={() => setShowEditor(false)} wide>
          <p className="muted small">
            Components execute top-to-bottom through the backend. Reorder, add or remove stages, then save as a new
            version — previous versions stay available in the pipeline history. Flat settings (top_k, strategy hints)
            already on this pipeline are preserved.
          </p>
          <form onSubmit={saveEditorVersion}>
            <div className="stack" style={{ gap: 8, marginBottom: 12 }}>
              {editorComponents.length === 0 && <p className="muted">No components yet — add one below.</p>}
              {editorComponents.map((comp: any, i: number) => (
                <div key={i} className="row">
                  <Badge>{i + 1}</Badge>
                  <select
                    aria-label={`Component ${i + 1} type`}
                    value={comp.type}
                    onChange={(e) => setEditorComponents((comps) => comps.map((c, j) => (j === i ? { ...c, type: e.target.value } : c)))}
                    style={{ flex: 1 }}
                  >
                    {COMPONENT_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
                  </select>
                  <button type="button" className="icon-btn" title="Move up" disabled={i === 0} onClick={() => moveComponent(i, -1)}><ArrowUp size={15} /></button>
                  <button type="button" className="icon-btn" title="Move down" disabled={i === editorComponents.length - 1} onClick={() => moveComponent(i, 1)}><ArrowDown size={15} /></button>
                  <button
                    type="button"
                    className="icon-btn danger"
                    title="Remove component"
                    onClick={() => setEditorComponents((comps) => comps.filter((_, j) => j !== i))}
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              ))}
            </div>
            <div className="row">
              <select aria-label="New component type" value={newComponentType} onChange={(e) => setNewComponentType(e.target.value)} style={{ flex: 1 }}>
                {COMPONENT_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setEditorComponents((comps) => [...comps, { type: newComponentType, params: {} }])}
              >
                <Plus size={14} /> Add component
              </button>
            </div>
            <div className="row-actions">
              <button className="btn btn-primary" type="submit">Save as new version</button>
              <button className="btn" type="button" onClick={() => setShowEditor(false)}>Cancel</button>
            </div>
          </form>
        </Modal>
      )}

      {showVersion && selected && (
        <Modal title={`New version of ${selected.name}`} onClose={() => setShowVersion(false)} wide>
          <form onSubmit={saveVersion}>
            <Field label="Pipeline config (JSON)" hint="Components are validated server-side against the executable registry.">
              <textarea rows={14} value={newVersionText} onChange={(e) => setNewVersionText(e.target.value)} className="mono" />
            </Field>
            <div className="row-actions">
              <button className="btn btn-primary" type="submit">Save version</button>
              <button className="btn" type="button" onClick={() => setShowVersion(false)}>Cancel</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}

export function TracesPage({ workspaceId }: PageProps) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [traces, setTraces] = useState<any[]>([]);
  const [kind, setKind] = useState("");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<any>(null);

  const load = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (kind) params.set("kind", kind);
      if (query) params.set("q", query);
      const rows = await get<any[]>(`/api/v1/workspaces/${workspaceId}/traces?${params.toString()}`);
      setTraces(rows);
      if (selected) {
        const fresh = rows.find((r) => r.id === selected.id);
        if (fresh) setSelected(fresh);
      }
    } catch (err: any) {
      setError(err?.message || "Failed to load traces");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId, kind]);

  if (loading && traces.length === 0) return <Skeleton rows={6} />;

  return (
    <div className="stack">
      <ErrorBox error={error} />
      <div className="row-wrap">
        <label className="row"><Search size={16} /><input type="search" placeholder="Search queries…" value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => e.key === "Enter" && load()} style={{ minWidth: 220 }} aria-label="Search traces" /></label>
        <select value={kind} onChange={(e) => setKind(e.target.value)} style={{ maxWidth: 200 }} aria-label="Trace kind">
          <option value="">All kinds</option><option value="rag">RAG</option><option value="pipeline">Pipeline</option><option value="agent">Agent</option><option value="evaluation">Evaluation</option>
        </select>
        <button className="btn" onClick={load}>Search</button>
      </div>

      <div className="grid grid-2" style={{ alignItems: "start" }}>
        <section className="card">
          <h3>Executions ({traces.length})</h3>
          {traces.length === 0 && !loading ? (
            <EmptyState title="No traces yet" hint="Run a chat, pipeline, agent or evaluation and its full trace — retrieval, scores, context and stage timings — will be recorded here." />
          ) : (
            <div className="table-wrap">
              <table className="data table-fixed">
                <colgroup><col style={{ width: "42%" }} /><col style={{ width: "22%" }} /><col style={{ width: "20%" }} /><col style={{ width: "16%" }} /></colgroup>
                <thead><tr><th>Query</th><th>Kind</th><th>Model</th><th>When</th></tr></thead>
                <tbody>
                  {traces.map((t) => (
                    <tr key={t.id} onClick={() => setSelected(t)} style={{ cursor: "pointer", background: selected?.id === t.id ? "var(--accent-soft)" : undefined }}>
                      <td>{t.query.slice(0, 55)}{t.abstained ? <div><Badge tone="warning">abstained</Badge></div> : null}</td>
                      <td><Badge>{t.kind}</Badge></td>
                      <td className="small">{t.model_name || "—"}</td>
                      <td className="muted small">{fmtDateShort(t.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card">
          <h3>Trace detail</h3>
          {!selected ? (
            <p className="muted">Select an execution to inspect why its answer was generated — rewritten query, hits with scores, final context, model parameters and stage timings.</p>
          ) : (
            <div className="stack" style={{ gap: 12 }}>
              <dl className="kv">
                <dt>Query</dt><dd>{selected.query}</dd>
                {selected.rewritten_query && <><dt>Rewritten</dt><dd>{selected.rewritten_query}</dd></>}
                <dt>Strategy</dt><dd>{selected.strategy}</dd>
                <dt>Model</dt><dd>{selected.model_name || "—"}</dd>
                <dt>Tokens / cost</dt><dd>{selected.prompt_tokens} + {selected.completion_tokens} · ${Number(selected.estimated_cost_usd || 0).toFixed(6)}</dd>
                <dt>Latency</dt><dd>{selected.timings_ms?.total_ms != null ? `${selected.timings_ms.total_ms} ms` : "—"}</dd>
                {selected.error && <><dt>Error / reason</dt><dd style={{ color: "var(--danger)" }}>{selected.error}</dd></>}
              </dl>
              <div>
                <strong className="small">Stage timings</strong>
                {(selected.stages || []).map((s: any, i: number) => (
                  <div key={i} className="trace-stage">
                    <span className="mono">{s.stage}</span>
                    <span className="muted">{s.ms} ms</span>
                    <span className="muted small">{s.detail ? JSON.stringify(s.detail).slice(0, 140) : ""}</span>
                  </div>
                ))}
                {Object.entries(selected.timings_ms || {}).filter(([k]) => k !== "total_ms").map(([k, v]) => (
                  <div key={k} className="trace-stage"><span className="mono">{k}</span><span className="muted">{String(v)} ms</span></div>
                ))}
              </div>
              <div>
                <strong className="small">Retrieved evidence ({(selected.hits || []).length})</strong>
                {(selected.hits || []).map((h: any, i: number) => (
                  <div key={i} className="source-card">
                    <div className="row-wrap">
                      <Badge>#{h.rank}</Badge>
                      <strong className="small">{h.filename || h.document_id}</strong>
                      {h.page ? <Badge>page {h.page}</Badge> : null}
                      <span className="small muted">score {h.score}</span>
                      {h.rerank_score != null && <span className="small muted">rerank {h.rerank_score}</span>}
                    </div>
                    <p>{h.text}</p>
                  </div>
                ))}
              </div>
              <div>
                <strong className="small">Final context</strong>
                <pre className="mono" style={{ whiteSpace: "pre-wrap", maxHeight: 240, overflowY: "auto", background: "var(--surface-2)", padding: 10, borderRadius: 8 }}>{selected.context || "(empty — nothing was retrieved)"}</pre>
              </div>
              <div>
                <strong className="small">Final answer</strong>
                <Markdown text={selected.answer || "(abstained — no answer emitted)"} />
              </div>
              <JsonView data={{ params: selected.params, hits: selected.hits }} />
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
