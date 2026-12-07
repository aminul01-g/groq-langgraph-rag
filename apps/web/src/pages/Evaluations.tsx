import React, { useEffect, useState } from "react";
import { Download, FlaskConical, Play, Trash2, Upload } from "lucide-react";
import { del, get, post } from "../api";
import { Badge, EmptyState, ErrorBox, Field, Skeleton, useConfirm } from "../components/ui";
import { fmtDate, type PageProps } from "../types";

function MetricBar({ value }: { value: number }) {
  const pct = Math.max(0, Math.min(100, value * 100));
  return (
    <div className="row" style={{ gap: 8 }}>
      <div className="metric-bar"><div style={{ width: `${pct}%` }} /></div>
      <span className="mono">{value.toFixed(4)}</span>
    </div>
  );
}

export default function EvaluationsPage({ workspaceId, toast }: PageProps) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [datasets, setDatasets] = useState<any[]>([]);
  const [experiments, setExperiments] = useState<any[]>([]);
  const [kbs, setKbs] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [selectedDataset, setSelectedDataset] = useState<any>(null);
  const [selectedExperiment, setSelectedExperiment] = useState<any>(null);
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [comparison, setComparison] = useState<any>(null);
  const [datasetForm, setDatasetForm] = useState({ name: "", description: "" });
  const [caseForm, setCaseForm] = useState({ question: "", reference_answer: "", relevant_chunk_ids: "", relevant_doc_ids: "" });
  const [expForm, setExpForm] = useState({ name: "", dataset_id: "", kb_id: "", judge_model_id: "" });
  const { confirm, dialog } = useConfirm();

  const load = async () => {
    setLoading(true);
    try {
      const [ds, exps, kbRows, ms] = await Promise.all([
        get(`/api/v1/workspaces/${workspaceId}/evaluation-datasets`),
        get(`/api/v1/workspaces/${workspaceId}/evaluation-experiments`),
        get(`/api/v1/workspaces/${workspaceId}/knowledge-bases`),
        get(`/api/v1/workspaces/${workspaceId}/models`),
      ]);
      setDatasets(ds);
      setExperiments(exps);
      setKbs(kbRows);
      setModels(ms);
      if (ds.length && !selectedDataset) {
        const first = await get<any>(`/api/v1/workspaces/${workspaceId}/evaluation-datasets/${ds[0].id}`);
        setSelectedDataset(first);
      }
      if (selectedExperiment) {
        // Refresh the detail too — otherwise the card stays "queued" forever
        // even though the list (and backend) have moved on to completed.
        try {
          const fresh = await get<any>(`/api/v1/workspaces/${workspaceId}/evaluation-experiments/${selectedExperiment.id}`);
          setSelectedExperiment(fresh);
        } catch {
          /* keep the last known detail on transient failures */
        }
      } else if (exps.length) {
        const first = await get<any>(`/api/v1/workspaces/${workspaceId}/evaluation-experiments/${exps[0].id}`);
        setSelectedExperiment(first);
      }
    } catch (err: any) {
      setError(err?.message || "Failed to load evaluation lab");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId]);

  async function openDataset(id: string) {
    const row = await get<any>(`/api/v1/workspaces/${workspaceId}/evaluation-datasets/${id}`);
    setSelectedDataset(row);
    setExpForm((f) => ({ ...f, dataset_id: id }));
  }

  async function openExperiment(id: string) {
    const row = await get<any>(`/api/v1/workspaces/${workspaceId}/evaluation-experiments/${id}`);
    setSelectedExperiment(row);
  }

  async function createDataset(event: React.FormEvent) {
    event.preventDefault();
    try {
      const row = await post<any>(`/api/v1/workspaces/${workspaceId}/evaluation-datasets`, datasetForm);
      toast("Dataset created");
      setDatasetForm({ name: "", description: "" });
      await load();
      await openDataset(row.id);
    } catch (err: any) {
      toast(err?.message || "Failed to create dataset", "error");
    }
  }

  async function addCase(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedDataset) return;
    try {
      await post(`/api/v1/workspaces/${workspaceId}/evaluation-datasets/${selectedDataset.id}/cases`, {
        question: caseForm.question,
        reference_answer: caseForm.reference_answer,
        relevant_chunk_ids: caseForm.relevant_chunk_ids.split(",").map((s) => s.trim()).filter(Boolean),
        relevant_doc_ids: caseForm.relevant_doc_ids.split(",").map((s) => s.trim()).filter(Boolean),
      });
      toast("Case added");
      setCaseForm({ question: "", reference_answer: "", relevant_chunk_ids: "", relevant_doc_ids: "" });
      await openDataset(selectedDataset.id);
    } catch (err: any) {
      toast(err?.message || "Failed to add case", "error");
    }
  }

  async function importJsonl(file: File) {
    if (!selectedDataset) return;
    const form = new FormData();
    form.append("file", file);
    try {
      const token = localStorage.getItem("rag_studio_access_token") || "";
      const resp = await fetch(`/api/v1/workspaces/${workspaceId}/evaluation-datasets/${selectedDataset.id}/cases/import-jsonl`, {
        method: "POST",
        body: form,
        headers: { Authorization: `Bearer ${token}` },
      });
      const body = await resp.json();
      if (!resp.ok) throw new Error(body.detail || "Import failed");
      toast(`Imported ${body.imported} case(s)${body.errors?.length ? `, ${body.errors.length} row(s) skipped` : ""}`);
      await openDataset(selectedDataset.id);
    } catch (err: any) {
      toast(err?.message || "Import failed", "error");
    }
  }

  async function runExperiment(event: React.FormEvent) {
    event.preventDefault();
    const dataset_id = expForm.dataset_id || selectedDataset?.id;
    if (!dataset_id || !expForm.kb_id) {
      toast("Select a dataset and knowledge base", "error");
      return;
    }
    try {
      const exp = await post<any>(`/api/v1/workspaces/${workspaceId}/evaluation-experiments`, {
        name: expForm.name || "Evaluation experiment",
        kb_id: expForm.kb_id,
        config: { dataset_id, judge_model_id: expForm.judge_model_id || undefined },
      });
      toast("Experiment queued — refresh status in a moment");
      setExpForm({ ...expForm, name: "" });
      await load();
      await openExperiment(exp.id);
    } catch (err: any) {
      toast(err?.message || "Failed to start experiment", "error");
    }
  }

  async function importBaseline() {
    try {
      const row = await post<any>(`/api/v1/workspaces/${workspaceId}/evaluation-experiments/baseline/scifact/import`);
      toast("Frozen SciFact baseline imported (read-only)");
      await load();
      await openExperiment(row.id);
    } catch (err: any) {
      toast(err?.message || "Baseline import failed", "error");
    }
  }

  async function compare() {
    if (compareIds.length < 2) {
      toast("Select at least two experiments to compare", "error");
      return;
    }
    try {
      const data = await get<any>(`/api/v1/workspaces/${workspaceId}/evaluation-experiments/compare?ids=${compareIds.join(",")}`);
      setComparison(data);
    } catch (err: any) {
      toast(err?.message || "Comparison failed", "error");
    }
  }

  async function exportExperiment(id: string, format: "json" | "csv") {
    const token = localStorage.getItem("rag_studio_access_token") || "";
    const resp = await fetch(`/api/v1/workspaces/${workspaceId}/evaluation-experiments/${id}/export?format=${format}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${id}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  }

  if (loading) return <Skeleton rows={6} />;

  const primaryMetric = selectedExperiment?.metrics?.["recall@5_chunks"] ?? selectedExperiment?.metrics?.["recall@5_docs"];
  const ci = selectedExperiment?.metrics?.["primary_recall@5_ci95_low"] != null
    ? `[${Number(selectedExperiment.metrics["primary_recall@5_ci95_low"]).toFixed(3)}, ${Number(selectedExperiment.metrics["primary_recall@5_ci95_high"]).toFixed(3)}]`
    : null;

  return (
    <div className="stack">
      {dialog}
      <ErrorBox error={error} />
      <div className="grid grid-2" style={{ alignItems: "start" }}>
        <section className="card">
          <h3>Evaluation datasets</h3>
          <form onSubmit={createDataset} className="row" style={{ marginBottom: 12 }}>
            <input type="text" required placeholder="Dataset name" value={datasetForm.name} onChange={(e) => setDatasetForm({ ...datasetForm, name: e.target.value })} aria-label="Dataset name" />
            <button className="btn btn-primary" type="submit">Create</button>
          </form>
          {datasets.length === 0 ? (
            <EmptyState title="No datasets yet" hint="Create a dataset, add cases with known relevant chunks/documents, then run experiments against any knowledge base." />
          ) : (
            <div className="stack" style={{ gap: 8 }}>
              {datasets.map((ds) => (
                <div key={ds.id} className="row" style={{ border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}>
                  <button className="btn btn-ghost btn-sm" style={{ paddingLeft: 0, fontWeight: 700 }} onClick={() => openDataset(ds.id)}>{ds.name}</button>
                  <span className="muted small">v{ds.version}</span>
                  <span className="spacer" />
                  <button className="icon-btn danger" aria-label="Delete dataset" onClick={async () => {
                    if (await confirm(`Delete dataset "${ds.name}" and its cases?`)) {
                      await del(`/api/v1/workspaces/${workspaceId}/evaluation-datasets/${ds.id}`);
                      toast("Dataset deleted");
                      setSelectedDataset(null);
                      await load();
                    }
                  }}><Trash2 size={15} /></button>
                </div>
              ))}
            </div>
          )}

          {selectedDataset && (
            <div style={{ marginTop: 16 }}>
              <h3>Cases in “{selectedDataset.name}” ({selectedDataset.case_count ?? selectedDataset.cases?.length ?? 0})</h3>
              <form onSubmit={addCase} className="stack" style={{ gap: 8, marginBottom: 12 }}>
                <Field label="Question"><input type="text" required value={caseForm.question} onChange={(e) => setCaseForm({ ...caseForm, question: e.target.value })} /></Field>
                <Field label="Reference answer (optional)"><input type="text" value={caseForm.reference_answer} onChange={(e) => setCaseForm({ ...caseForm, reference_answer: e.target.value })} /></Field>
                <div className="form-grid">
                  <Field label="Relevant chunk IDs (comma-separated)" hint="Content-addressed ids from the chunk inspector"><input type="text" value={caseForm.relevant_chunk_ids} onChange={(e) => setCaseForm({ ...caseForm, relevant_chunk_ids: e.target.value })} className="mono" /></Field>
                  <Field label="Relevant document IDs (comma-separated)"><input type="text" value={caseForm.relevant_doc_ids} onChange={(e) => setCaseForm({ ...caseForm, relevant_doc_ids: e.target.value })} className="mono" /></Field>
                </div>
                <div><button className="btn btn-sm btn-primary" type="submit">Add case</button></div>
              </form>
              <label className="btn btn-sm">
                <Upload size={14} /> Import JSONL file
                <input type="file" hidden accept=".jsonl,.ndjson" onChange={(e) => { const f = e.target.files?.[0]; if (f) importJsonl(f); e.target.value = ""; }} />
              </label>
              <span className="muted small" style={{ marginLeft: 8 }}>Each line: {"{ \"question\": …, \"relevant_chunk_ids\": […] }"}</span>
              <div className="stack" style={{ marginTop: 12, gap: 6 }}>
                {(selectedDataset.cases || []).map((c: any) => (
                  <div key={c.id} className="source-card" style={{ marginBottom: 0 }}>
                    <strong className="small">{c.question}</strong>
                    <div className="muted small">
                      chunks: {(c.relevant_chunk_ids || []).join(", ") || "—"} · docs: {(c.relevant_doc_ids || []).join(", ") || "—"}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        <section className="card">
          <h3>Run an experiment</h3>
          <form onSubmit={runExperiment} className="stack" style={{ gap: 4 }}>
            <Field label="Experiment name"><input type="text" value={expForm.name} onChange={(e) => setExpForm({ ...expForm, name: e.target.value })} placeholder="Hybrid vs dense smoke" /></Field>
            <div className="form-grid">
              <Field label="Dataset">
                <select required value={expForm.dataset_id || selectedDataset?.id || ""} onChange={(e) => setExpForm({ ...expForm, dataset_id: e.target.value })}>
                  <option value="">Select dataset…</option>
                  {datasets.map((ds) => <option key={ds.id} value={ds.id}>{ds.name}</option>)}
                </select>
              </Field>
              <Field label="Knowledge base">
                <select required value={expForm.kb_id} onChange={(e) => setExpForm({ ...expForm, kb_id: e.target.value })}>
                  <option value="">Select KB…</option>
                  {kbs.map((kb) => <option key={kb.id} value={kb.id}>{kb.name}</option>)}
                </select>
              </Field>
            </div>
            <Field label="Judge model (optional, LLM-judged metrics)" hint="Leave empty for purely measured metrics. Judge scores are labelled llm_judged and never mixed into measured aggregates.">
              <select value={expForm.judge_model_id} onChange={(e) => setExpForm({ ...expForm, judge_model_id: e.target.value })}>
                <option value="">No judge — measured metrics only</option>
                {models.filter((m) => m.role === "chat").map((m) => <option key={m.id} value={m.id}>{m.display_name || m.model_id}</option>)}
              </select>
            </Field>
            <div><button className="btn btn-primary" type="submit"><Play size={15} /> Run experiment</button></div>
          </form>
          <div className="row-actions">
            <button className="btn btn-sm" onClick={load}><FlaskConical size={14} /> Refresh experiments</button>
            <button className="btn btn-sm" onClick={importBaseline}>Import frozen SciFact baseline</button>
          </div>
          <p className="muted small">The frozen baseline is the measured BEIR SciFact result shipped with this repo (dense nDCG@10 0.7215). New platform experiments are recorded separately and can be compared against it.</p>

          <h3 style={{ marginTop: 16 }}>Experiments</h3>
          {experiments.length === 0 ? (
            <p className="muted small">No experiments yet.</p>
          ) : (
            <div className="stack" style={{ gap: 6 }}>
              {experiments.map((exp) => (
                <div key={exp.id} className="row" style={{ border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}>
                  <input
                    type="checkbox"
                    aria-label={`Compare ${exp.name}`}
                    checked={compareIds.includes(exp.id)}
                    onChange={(e) => setCompareIds((ids) => (e.target.checked ? [...ids, exp.id] : ids.filter((x) => x !== exp.id)))}
                  />
                  <button className="btn btn-ghost btn-sm" style={{ paddingLeft: 0, fontWeight: 700 }} onClick={() => openExperiment(exp.id)}>{exp.name}</button>
                  <Badge tone={exp.status === "completed" ? "success" : exp.status === "failed" ? "danger" : "warning"}>{exp.status}</Badge>
                  {exp.source === "frozen_benchmark" && <Badge>frozen baseline</Badge>}
                  <span className="muted small">{fmtDate(exp.created_at)}</span>
                </div>
              ))}
            </div>
          )}
          <div className="row-actions">
            <button className="btn btn-sm" onClick={compare}>Compare selected</button>
          </div>
          {comparison && (
            <div className="table-wrap">
              <table className="data">
                <thead><tr><th>Metric</th>{Object.entries(comparison.experiments).map(([id, e]: any) => <th key={id}>{e.name}</th>)}</tr></thead>
                <tbody>
                  {(comparison.metric_keys || []).map((key: string) => (
                    <tr key={key}>
                      <td className="mono">{key}</td>
                      {Object.values(comparison.experiments).map((e: any, i: number) => (
                        <td key={i} className="mono">{typeof e.metrics[key] === "number" ? Number(e.metrics[key]).toFixed(4) : e.metrics[key] ?? "—"}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {selectedExperiment && (
        <section className="card">
          <div className="row">
            <h3 style={{ margin: 0 }}>{selectedExperiment.name}</h3>
            <Badge tone={selectedExperiment.status === "completed" ? "success" : "warning"}>{selectedExperiment.status}</Badge>
            {selectedExperiment.source === "frozen_benchmark" && <Badge>frozen benchmark — read-only import</Badge>}
            <span className="spacer" />
            <button className="btn btn-sm" onClick={() => exportExperiment(selectedExperiment.id, "json")}><Download size={14} /> JSON</button>
            <button className="btn btn-sm" onClick={() => exportExperiment(selectedExperiment.id, "csv")}><Download size={14} /> CSV</button>
          </div>
          {selectedExperiment.error && <div className="alert alert-error" style={{ marginTop: 10 }}>{selectedExperiment.error}</div>}
          {selectedExperiment.status === "completed" && (
            <>
              <div className="grid grid-4" style={{ marginTop: 12 }}>
                <div className="card stat-card" style={{ boxShadow: "none" }}>
                  <div className="stat-value">{typeof primaryMetric === "number" ? primaryMetric.toFixed(4) : "—"}</div>
                  <div className="stat-label">Primary recall@5 {ci ? `(95% CI ${ci})` : ""}</div>
                </div>
                <div className="card stat-card" style={{ boxShadow: "none" }}>
                  <div className="stat-value">{selectedExperiment.metrics?.["cases"] ?? "—"}</div>
                  <div className="stat-label">Cases</div>
                </div>
                <div className="card stat-card" style={{ boxShadow: "none" }}>
                  <div className="stat-value">{selectedExperiment.metrics?.["total_tokens"] ?? "—"}</div>
                  <div className="stat-label">Tokens (recorded)</div>
                </div>
                <div className="card stat-card" style={{ boxShadow: "none" }}>
                  <div className="stat-value">${Number(selectedExperiment.metrics?.["total_estimated_cost_usd"] || 0).toFixed(4)}</div>
                  <div className="stat-label">Estimated cost</div>
                </div>
              </div>
              <div className="table-wrap" style={{ marginTop: 12 }}>
                <table className="data">
                  <thead><tr><th>Metric</th><th>Mean</th><th>Kind</th></tr></thead>
                  <tbody>
                    {Object.entries(selectedExperiment.metrics || {})
                      .filter(([, v]) => typeof v === "number")
                      .map(([key, value]: any) => (
                        <tr key={key}>
                          <td className="mono">{key}</td>
                          <td style={{ minWidth: 200 }}><MetricBar value={Math.min(1, Math.max(0, Number(value)))} /></td>
                          <td>{key.includes("llm_judged") ? <Badge tone="warning">LLM-judged</Badge> : <Badge tone="success">measured</Badge>}</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
              <p className="muted small">{selectedExperiment.metrics?.metric_note || ""}</p>
              {(selectedExperiment.results || []).length > 0 && (
                <div className="table-wrap">
                  <table className="data">
                    <thead><tr><th>Answer</th><th>Retrieved</th><th>Latency</th></tr></thead>
                    <tbody>
                      {selectedExperiment.results.map((r: any) => (
                        <tr key={r.id}>
                          <td>{r.answer?.slice(0, 120) || "(abstained)"}</td>
                          <td className="mono small">{(r.retrieved || []).map((x: any) => x.chunk_id).join(", ")}</td>
                          <td className="mono">{Number(r.latency_ms).toFixed(1)} ms</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
          {selectedExperiment.status !== "completed" && selectedExperiment.status !== "failed" && (
            <p className="muted" style={{ marginTop: 10 }}>Experiment is {selectedExperiment.status} — it runs in the background. Refresh experiments above to see results.</p>
          )}
        </section>
      )}
    </div>
  );
}
