import React, { useEffect, useMemo, useState } from "react";
import { Bot, Network, Play } from "lucide-react";
import { get, post } from "../api";
import { Badge, EmptyState, ErrorBox, Field, Markdown, Skeleton } from "../components/ui";
import type { PageProps } from "../types";

const TASK_TYPES = [
  { value: "research", label: "Research", hint: "Plans sub-queries, retrieves per sub-query, then synthesises." },
  { value: "summarize", label: "Summarise", hint: "Summarises the retrieved passages with citations." },
  { value: "compare", label: "Compare", hint: "Contrasts agreements and differences across passages." },
  { value: "extract", label: "Extract (JSON)", hint: "Asks for JSON matching the fields described in your prompt." },
  { value: "contradiction", label: "Contradictions", hint: "Builds the deterministic claim/evidence map over retrieved passages." },
  { value: "report", label: "Report", hint: "Produces a structured Markdown report from the evidence." },
];

export function AgentsPage({ workspaceId, toast }: PageProps) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [kbs, setKbs] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [taskType, setTaskType] = useState("research");
  const [prompt, setPrompt] = useState("");
  const [selectedKbs, setSelectedKbs] = useState<string[]>([]);
  const [modelId, setModelId] = useState("");
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<any>(null);

  useEffect(() => {
    (async () => {
      try {
        const [kbRows, ms] = await Promise.all([
          get(`/api/v1/workspaces/${workspaceId}/knowledge-bases`),
          get(`/api/v1/workspaces/${workspaceId}/models`),
        ]);
        setKbs(kbRows);
        setModels(ms);
        if (kbRows.length) setSelectedKbs([kbRows[0].id]);
      } catch (err: any) {
        setError(err?.message || "Failed to load");
      } finally {
        setLoading(false);
      }
    })();
  }, [workspaceId]);

  async function run(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedKbs.length) {
      toast("Select at least one knowledge base", "error");
      return;
    }
    setRunning(true);
    setResult(null);
    try {
      const outcome = await post<any>(`/api/v1/workspaces/${workspaceId}/agents/run`, {
        task_type: taskType,
        prompt,
        kb_ids: selectedKbs,
        model_id: modelId || undefined,
      });
      setResult(outcome);
    } catch (err: any) {
      toast(err?.message || "Agent run failed", "error");
      setError(err?.message || "Agent run failed");
    } finally {
      setRunning(false);
    }
  }

  if (loading) return <Skeleton rows={5} />;
  const task = TASK_TYPES.find((t) => t.value === taskType);

  return (
    <div className="stack">
      <ErrorBox error={error} />
      <div className="grid grid-2" style={{ alignItems: "start" }}>
        <section className="card">
          <h3><Bot size={17} /> Run an agent workflow</h3>
          <p className="muted small">Agents run on LangGraph when available (same tools, deterministic loop otherwise). Tools are allowlisted to knowledge-base retrieval, synthesis and the evidence map — steps and time are bounded, and every step is traced.</p>
          <form onSubmit={run}>
            <div className="form-grid">
              <Field label="Task type">
                <select value={taskType} onChange={(e) => setTaskType(e.target.value)}>
                  {TASK_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                </select>
              </Field>
              <Field label="Chat model">
                <select value={modelId} onChange={(e) => setModelId(e.target.value)}>
                  <option value="">Default</option>
                  {models.filter((m) => m.role === "chat").map((m) => <option key={m.id} value={m.id}>{m.display_name || m.model_id}</option>)}
                </select>
              </Field>
            </div>
            <p className="muted small" style={{ marginTop: -4 }}>{task?.hint}</p>
            <Field label="Knowledge bases (agent may only read these)">
              {kbs.length === 0 ? <p className="muted small">No knowledge bases — create one first.</p> : kbs.map((kb) => (
                <label key={kb.id} className="check-row">
                  <input type="checkbox" checked={selectedKbs.includes(kb.id)} onChange={(e) => setSelectedKbs((ids) => (e.target.checked ? [...ids, kb.id] : ids.filter((x) => x !== kb.id)))} />
                  {kb.name}
                </label>
              ))}
            </Field>
            <Field label="Task prompt">
              <textarea required rows={4} value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder={taskType === "extract" ? "Extract JSON with fields: title, authors[], year — from the papers." : "Describe what the agent should research or produce…"} />
            </Field>
            <button className="btn btn-primary" type="submit" disabled={running || !selectedKbs.length}>
              <Play size={15} /> {running ? "Running…" : "Run agent"}
            </button>
          </form>
        </section>

        <section className="card">
          <h3>Result</h3>
          {!result ? (
            <EmptyState title="Nothing run yet" hint="The agent's answer, executed steps and retrieved evidence will appear here. Full traces are also stored under Execution Traces." />
          ) : (
            <div className="stack" style={{ gap: 10 }}>
              <div className="row-wrap">
                <Badge>{result.task_type}</Badge>
                <span className="muted small">trace {result.trace_id?.slice(0, 8)}…</span>
                <span className="muted small">{result.langgraph_used ? "LangGraph graph executed" : "deterministic loop (LangGraph unavailable)"} · {(result.hits || []).length} passages</span>
              </div>
              <Markdown text={result.answer || "(no answer produced)"} />
              {result.evidence_map && (
                <details className="json-view">
                  <summary>Evidence map</summary>
                  <pre>{JSON.stringify(result.evidence_map, null, 2).slice(0, 6000)}</pre>
                </details>
              )}
              <div>
                <strong className="small">Execution steps</strong>
                <div className="step-list" style={{ marginTop: 6 }}>
                  {(result.steps || []).map((step: any, i: number) => (
                    <div key={i} className="step">
                      <strong>{step.tool}</strong>
                      <span className="muted"> — {JSON.stringify(step).slice(0, 220)}</span>
                    </div>
                  ))}
                </div>
              </div>
              {(result.hits || []).length > 0 && (
                <details className="json-view">
                  <summary>Retrieved passages ({result.hits.length})</summary>
                  <pre>{JSON.stringify(result.hits, null, 2).slice(0, 6000)}</pre>
                </details>
              )}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

export function GraphPage({ workspaceId, toast }: PageProps) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [kbs, setKbs] = useState<any[]>([]);
  const [kbId, setKbId] = useState("");
  const [graph, setGraph] = useState<any>({ nodes: [], edges: [] });
  const [selectedEdge, setSelectedEdge] = useState<any>(null);
  const [selectedNode, setSelectedNode] = useState<any>(null);
  const [source, setSource] = useState<any>(null);
  const [extracting, setExtracting] = useState(false);
  const [models, setModels] = useState<any[]>([]);
  const [modelId, setModelId] = useState("");

  const loadGraph = async (id: string) => {
    if (!id) return;
    const data = await get<any>(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${id}/graph`);
    setGraph(data);
    setSelectedEdge(null);
    setSelectedNode(null);
    setSource(null);
  };

  useEffect(() => {
    (async () => {
      try {
        const [kbRows, ms] = await Promise.all([
          get(`/api/v1/workspaces/${workspaceId}/knowledge-bases`),
          get(`/api/v1/workspaces/${workspaceId}/models`),
        ]);
        setKbs(kbRows);
        setModels(ms);
        if (kbRows.length) {
          setKbId(kbRows[0].id);
          await loadGraph(kbRows[0].id);
        }
      } catch (err: any) {
        setError(err?.message || "Failed to load graph");
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId]);

  const layout = useMemo(() => {
    const nodes = graph.nodes || [];
    const positions = new Map<string, { x: number; y: number }>();
    const cx = 420;
    const cy = 210;
    // Spread nodes over (almost) the whole viewBox regardless of count —
    // a radius scaled by node count left small graphs as a tiny cluster in
    // the middle of a large, mostly-empty canvas.
    const rx = 335;
    const ry = 148;
    nodes.forEach((node: any, i: number) => {
      const angle = (i / Math.max(1, nodes.length)) * Math.PI * 2 - Math.PI / 2;
      positions.set(node.id, { x: cx + rx * Math.cos(angle), y: cy + ry * Math.sin(angle) });
    });
    return positions;
  }, [graph]);

  async function extract() {
    if (!kbId) return;
    setExtracting(true);
    try {
      const job = await post<any>(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${kbId}/graph/extract?model_id=${encodeURIComponent(modelId)}`, {});
      toast(`Extraction queued (${job.job_id?.slice(0, 8)}…) — refreshing in a few seconds`);
      setTimeout(() => loadGraph(kbId).catch(() => undefined), 2500);
      setTimeout(() => loadGraph(kbId).catch(() => undefined), 6000);
    } catch (err: any) {
      toast(err?.message || "Extraction failed to queue", "error");
    } finally {
      setExtracting(false);
    }
  }

  async function showSource(edge: any) {
    setSelectedEdge(edge);
    setSource(null);
    if (!edge.chunk_id) return;
    try {
      const data = await get<any>(`/api/v1/workspaces/${workspaceId}/graph/sources/${edge.chunk_id}`);
      setSource(data);
    } catch (err: any) {
      toast(err?.message || "Source not found", "error");
    }
  }

  if (loading) return <Skeleton rows={5} />;

  const nodePos = (id: string) => layout.get(id) || { x: 420, y: 210 };

  return (
    <div className="stack">
      <ErrorBox error={error} />
      <div className="row-wrap">
        <select value={kbId} onChange={async (e) => { setKbId(e.target.value); await loadGraph(e.target.value); }} style={{ maxWidth: 260 }} aria-label="Knowledge base">
          <option value="">Select knowledge base…</option>
          {kbs.map((kb) => <option key={kb.id} value={kb.id}>{kb.name}</option>)}
        </select>
        <select value={modelId} onChange={(e) => setModelId(e.target.value)} style={{ maxWidth: 240 }} aria-label="Extraction model">
          <option value="">Offline heuristic extraction</option>
          {models.filter((m) => m.role === "chat").map((m) => <option key={m.id} value={m.id}>{m.display_name || m.model_id} (LLM)</option>)}
        </select>
        <button className="btn btn-primary" onClick={extract} disabled={!kbId || extracting}>
          <Network size={15} /> {extracting ? "Queuing…" : "Extract entities & relations"}
        </button>
        <span className="muted small">{graph.nodes?.length || 0} entities · {graph.edges?.length || 0} relationships</span>
      </div>

      {(!graph.nodes || graph.nodes.length === 0) ? (
        <EmptyState title="No graph yet" hint="Run extraction to pull entities and relationships out of this knowledge base. With the mock provider a transparent offline heuristic is used; with a chat model, structured LLM extraction runs instead." />
      ) : (
        <div className="graph-layout">
          <svg className="graph-svg" viewBox="0 0 840 420" role="img" aria-label="Knowledge graph visualisation">
            {(graph.edges || []).map((edge: any) => {
              const a = nodePos(edge.source);
              const b = nodePos(edge.target);
              const active = selectedEdge?.id === edge.id;
              return (
                <g key={edge.id} onClick={() => showSource(edge)} style={{ cursor: "pointer" }}>
                  <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={active ? "var(--accent)" : "var(--border)"} strokeWidth={active ? 2.5 : 1.2} />
                  <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 4} textAnchor="middle" fontSize="10" fill="var(--text-muted)">
                    {edge.relation}
                  </text>
                </g>
              );
            })}
            {(graph.nodes || []).map((node: any) => {
              const p = nodePos(node.id);
              const active = selectedNode?.id === node.id;
              return (
                <g key={node.id} onClick={() => { setSelectedNode(node); setSelectedEdge(null); }} style={{ cursor: "pointer" }}>
                  <circle cx={p.x} cy={p.y} r={active ? 13 : 10} fill={active ? "var(--accent)" : "var(--accent-soft)"} stroke="var(--accent)" strokeWidth="1.5" />
                  <text x={p.x} y={p.y + 24} textAnchor="middle" fontSize="11" fontWeight={active ? 700 : 400} fill="var(--text)">
                    {node.name.length > 26 ? `${node.name.slice(0, 24)}…` : node.name}
                  </text>
                </g>
              );
            })}
          </svg>
          <section className="card">
            {selectedEdge ? (
              <>
                <h3>Relationship</h3>
                <p><strong>{selectedEdge.source_name}</strong> —{selectedEdge.relation}→ <strong>{selectedEdge.target_name}</strong></p>
                <p className="muted small">Confidence {selectedEdge.confidence} · click a line in the graph to inspect its source passage.</p>
                {source ? (
                  <>
                    <h3 style={{ marginTop: 12 }}>Source passage</h3>
                    <div className="row-wrap">
                      <Badge>{source.document?.filename || "document"}</Badge>
                      {source.page ? <Badge>page {source.page}</Badge> : null}
                    </div>
                    <p className="small" style={{ whiteSpace: "pre-wrap" }}>{source.text}</p>
                  </>
                ) : (
                  <p className="muted small">Evidence: {selectedEdge.evidence}</p>
                )}
              </>
            ) : selectedNode ? (
              <>
                <h3>Entity</h3>
                <p><strong>{selectedNode.name}</strong></p>
                <p className="muted small">Type: {selectedNode.type}. Relationships involving it are highlighted when you click an edge.</p>
                <div className="stack" style={{ gap: 4 }}>
                  {(graph.edges || []).filter((e: any) => e.source === selectedNode.id || e.target === selectedNode.id).map((e: any) => (
                    <button key={e.id} className="btn btn-sm" style={{ justifyContent: "flex-start" }} onClick={() => showSource(e)}>
                      {e.source === selectedNode.id ? `${e.relation} → ${e.target_name}` : `${e.source_name} →${e.relation}`}
                    </button>
                  ))}
                </div>
              </>
            ) : (
              <p className="muted">Click an entity for its relationships, or click a connecting line to see the exact source passage the relationship was extracted from.</p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
