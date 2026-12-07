import React, { useEffect, useRef, useState } from "react";
import { Database, FileText, Link2, Plus, RefreshCw, Search, Trash2, Upload } from "lucide-react";
import { del, get, patch, post, uploadFile } from "../api";
import { Badge, EmptyState, ErrorBox, Field, Modal, Skeleton, statusTone, useConfirm } from "../components/ui";
import { fmtBytes, fmtDate, type PageProps } from "../types";

const STRATEGY_HINTS: Record<string, string> = {
  grounded: "Paragraph-aware chunker from the measured core (default).",
  recursive: "Classic separator-based splitting.",
  fixed: "Fixed windows with overlap.",
  sentence: "Groups whole sentences up to the size limit.",
  semantic: "Groups sentences by embedding similarity.",
  markdown: "Splits on Markdown headings first.",
  structure: "One chunk per document section/page.",
  parent_child: "Small embedded children, large retrieved parents.",
};

export default function KnowledgePage({ workspaceId, toast, navigate }: PageProps) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [kbs, setKbs] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [strategies, setStrategies] = useState<string[]>([]);
  const [vectorStores, setVectorStores] = useState<any[]>([]);
  const [selectedKbId, setSelectedKbId] = useState("");
  const [docs, setDocs] = useState<any[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [showKbForm, setShowKbForm] = useState(false);
  const [editingKb, setEditingKb] = useState<any>(null);
  const [kbForm, setKbForm] = useState({ name: "", description: "", embedding_model_id: "", vector_store: "local_exact", strategy: "grounded", chunk_size: "1200", chunk_overlap: "150" });
  const [url, setUrl] = useState("");
  const [uploadPct, setUploadPct] = useState<Record<string, number>>({});
  const [dragging, setDragging] = useState(false);
  const [docSearch, setDocSearch] = useState("");
  const [selectedDoc, setSelectedDoc] = useState<any>(null);
  const [chunks, setChunks] = useState<any[]>([]);
  const [chunkTotal, setChunkTotal] = useState(0);
  const [chunkQuery, setChunkQuery] = useState("");
  const [previewText, setPreviewText] = useState("");
  const [vectorInfo, setVectorInfo] = useState<any>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const replaceRef = useRef<HTMLInputElement>(null);
  const { confirm, dialog } = useConfirm();

  const selectedKb = kbs.find((k) => k.id === selectedKbId);

  const loadKbs = async () => {
    const rows = await get<any[]>(`/api/v1/workspaces/${workspaceId}/knowledge-bases`);
    setKbs(rows);
    if (rows.length && !rows.some((r) => r.id === selectedKbId)) setSelectedKbId(rows[0].id);
    if (!rows.length) setSelectedKbId("");
  };

  const loadDocs = async (kbId: string) => {
    if (!kbId) return;
    const [docRows, jobRows, vInfo] = await Promise.all([
      get<any[]>(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${kbId}/documents`),
      get<any[]>(`/api/v1/workspaces/${workspaceId}/ingestion-jobs`),
      get<any>(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${kbId}/vector-info`).catch(() => null),
    ]);
    setDocs(docRows);
    setJobs(jobRows.filter((j: any) => j.kb_id === kbId));
    setVectorInfo(vInfo);
  };

  useEffect(() => {
    (async () => {
      setLoading(true);
      try {
        const [ms, ss, vs] = await Promise.all([
          get(`/api/v1/workspaces/${workspaceId}/models`),
          get(`/api/v1/chunking-strategies`),
          get(`/api/v1/vector-stores`),
        ]);
        setModels(ms);
        setStrategies(ss.strategies || []);
        setVectorStores(vs);
        await loadKbs();
      } catch (err: any) {
        setError(err?.message || "Failed to load knowledge bases");
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId]);

  useEffect(() => {
    if (selectedKbId) loadDocs(selectedKbId).catch((e) => setError(e?.message || "Failed to load documents"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedKbId]);

  // Poll while any job/doc is in a transient state.
  useEffect(() => {
    const active = docs.some((d) => ["queued", "processing"].includes(d.status)) || jobs.some((j) => ["queued", "running"].includes(j.status));
    if (!active || !selectedKbId) return;
    const t = setInterval(() => loadDocs(selectedKbId).catch(() => undefined), 1800);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [docs, jobs, selectedKbId]);

  const loadChunks = async (doc: any, q = "") => {
    const data = await get<any>(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${doc.kb_id}/documents/${doc.id}/chunks?limit=200${q ? `&q=${encodeURIComponent(q)}` : ""}`);
    setChunks(data.items || []);
    setChunkTotal(data.total || 0);
  };

  async function openDoc(doc: any) {
    setSelectedDoc(doc);
    setChunkQuery("");
    try {
      const preview = await get<any>(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${doc.kb_id}/documents/${doc.id}/preview`);
      setPreviewText(preview.text_preview || "");
      await loadChunks(doc);
    } catch (err: any) {
      toast(err?.message || "Failed to load document", "error");
    }
  }

  async function saveKb(event: React.FormEvent) {
    event.preventDefault();
    const payload = {
      name: kbForm.name,
      description: kbForm.description,
      embedding_model_id: kbForm.embedding_model_id || null,
      vector_store: kbForm.vector_store,
      chunking_config: { strategy: kbForm.strategy, chunk_size: Number(kbForm.chunk_size) || 1200, chunk_overlap: Number(kbForm.chunk_overlap) || 150 },
      retrieval_config: editingKb?.retrieval_config || {},
    };
    try {
      if (editingKb) {
        await patch(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${editingKb.id}`, payload);
        toast("Knowledge base updated");
      } else {
        await post(`/api/v1/workspaces/${workspaceId}/knowledge-bases`, payload);
        toast("Knowledge base created");
      }
      setShowKbForm(false);
      setEditingKb(null);
      await loadKbs();
      if (payload && !editingKb) {
        const rows = await get<any[]>(`/api/v1/workspaces/${workspaceId}/knowledge-bases`);
        const created = [...rows].sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""))[0];
        if (created) setSelectedKbId(created.id);
      }
    } catch (err: any) {
      toast(err?.message || "Failed to save knowledge base", "error");
    }
  }

  async function uploadFiles(files: FileList | File[]) {
    if (!selectedKbId) return;
    for (const file of Array.from(files)) {
      try {
        await uploadFile(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${selectedKbId}/documents`, file, (pct) =>
          setUploadPct((p) => ({ ...p, [file.name]: pct })),
        );
        toast(`Uploaded ${file.name} — processing in background`);
      } catch (err: any) {
        if (err?.status === 409) toast(`${file.name}: duplicate content already in this knowledge base`, "error");
        else toast(`${file.name}: ${err?.message || "upload failed"}`, "error");
      } finally {
        setUploadPct((p) => ({ ...p, [file.name]: 0 }));
      }
    }
    await loadDocs(selectedKbId);
  }

  async function ingestUrl(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedKbId || !url.trim()) return;
    try {
      await post(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${selectedKbId}/documents/url`, { url: url.trim() });
      toast("URL queued for ingestion");
      setUrl("");
      await loadDocs(selectedKbId);
    } catch (err: any) {
      toast(err?.message || "URL ingestion failed", "error");
    }
  }

  if (loading) return <Skeleton rows={6} />;

  const filteredJobs = jobs.slice(0, 6);

  return (
    <div className="stack">
      {dialog}
      <ErrorBox error={error} />
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div>
          <h2>Knowledge bases</h2>
          <p>Documents are parsed, chunked and embedded by background jobs. Inspect the actual extracted chunks before you trust retrieval.</p>
        </div>
        <button className="btn btn-primary" onClick={() => { setEditingKb(null); setKbForm({ name: "", description: "", embedding_model_id: kbForm.embedding_model_id, vector_store: "local_exact", strategy: "grounded", chunk_size: "1200", chunk_overlap: "150" }); setShowKbForm(true); }}>
          <Plus size={16} /> New knowledge base
        </button>
      </div>

      {kbs.length === 0 ? (
        <EmptyState title="No knowledge bases yet" hint="Create one, pick an embedding model and a chunking strategy, then upload documents." />
      ) : (
        <>
          <div className="grid grid-3">
            {kbs.map((kb) => (
              <button
                key={kb.id}
                className="card"
                style={{ textAlign: "left", cursor: "pointer", borderColor: kb.id === selectedKbId ? "var(--accent)" : undefined }}
                onClick={() => setSelectedKbId(kb.id)}
              >
                <div className="row"><Database size={17} /><strong>{kb.name}</strong></div>
                <p className="muted small" style={{ margin: "6px 0" }}>{kb.description || "No description"}</p>
                <div className="row-wrap">
                  <Badge>{kb.chunking_config?.strategy || "grounded"}</Badge>
                  <Badge>{kb.vector_store}</Badge>
                </div>
              </button>
            ))}
          </div>

          {selectedKb && (
            <>
              <section className="card">
                <div className="row">
                  <h3 style={{ margin: 0 }}>{selectedKb.name}</h3>
                  <span className="spacer" />
                  <button className="btn btn-sm" onClick={() => { setEditingKb(selectedKb); setKbForm({ name: selectedKb.name, description: selectedKb.description || "", embedding_model_id: selectedKb.embedding_model_id || "", vector_store: selectedKb.vector_store, strategy: selectedKb.chunking_config?.strategy || "grounded", chunk_size: String(selectedKb.chunking_config?.chunk_size || 1200), chunk_overlap: String(selectedKb.chunking_config?.chunk_overlap || 150) }); setShowKbForm(true); }}>Edit configuration</button>
                  <button className="btn btn-sm" onClick={() => navigate("chat")}>Ask questions</button>
                </div>
                {vectorInfo && (
                  <p className="muted small" style={{ marginTop: 8 }}>
                    Vector store: <strong>{vectorInfo.adapter}</strong> · vectors: {vectorInfo.info?.count ?? "—"} · dim: {vectorInfo.info?.dim ?? "—"}
                    {vectorInfo.info?.error ? ` · ${vectorInfo.info.error}` : ""}
                  </p>
                )}
              </section>

              <div className="grid grid-2" style={{ alignItems: "start" }}>
                <section className="card">
                  <h3>Ingest documents</h3>
                  <div
                    className={`dropzone ${dragging ? "dragging" : ""}`}
                    onClick={() => fileRef.current?.click()}
                    onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
                    onDragLeave={() => setDragging(false)}
                    onDrop={(e) => { e.preventDefault(); setDragging(false); if (e.dataTransfer.files.length) uploadFiles(e.dataTransfer.files); }}
                    role="button" tabIndex={0}
                    onKeyDown={(e) => e.key === "Enter" && fileRef.current?.click()}
                  >
                    <Upload size={22} />
                    <div style={{ marginTop: 6 }}>Drag &amp; drop files here, or click to choose<br /><span className="small">PDF · DOCX · TXT · Markdown · CSV · JSON · HTML · ZIP</span></div>
                  </div>
                  <input ref={fileRef} type="file" hidden multiple accept=".pdf,.docx,.txt,.md,.csv,.json,.html,.htm,.zip" onChange={(e) => { if (e.target.files) uploadFiles(e.target.files); e.target.value = ""; }} />
                  {Object.entries(uploadPct).filter(([, v]) => v > 0).map(([name, pct]) => (
                    <div key={name} style={{ marginTop: 8 }}>
                      <div className="small muted">{name} — {pct}%</div>
                      <div className="progress"><div className="progress-bar" style={{ width: `${pct}%` }} /></div>
                    </div>
                  ))}
                  <form onSubmit={ingestUrl} className="row" style={{ marginTop: 14 }}>
                    <input type="url" placeholder="https://example.com/article.html" value={url} onChange={(e) => setUrl(e.target.value)} aria-label="URL to ingest" />
                    <button className="btn" type="submit"><Link2 size={15} /> Ingest URL</button>
                  </form>
                  <p className="muted small">URL ingestion is SSRF-guarded (private/reserved addresses are refused) in the background job.</p>

                  <h3 style={{ marginTop: 18 }}>Recent jobs</h3>
                  {filteredJobs.length === 0 ? <p className="muted small">No ingestion jobs yet.</p> : filteredJobs.map((job) => (
                    <div key={job.id} className="row" style={{ padding: "6px 0", borderBottom: "1px solid var(--border)" }}>
                      <Badge tone={statusTone(job.status)}>{job.status}</Badge>
                      <span className="small">{job.type}{job.stage ? ` · ${job.stage}` : ""}</span>
                      <span className="muted small">{job.error ? job.error.slice(0, 90) : job.stats?.chunks != null ? `${job.stats.chunks} chunk${job.stats.chunks === 1 ? "" : "s"}` : ""}</span>
                    </div>
                  ))}
                </section>

                <section className="card">
                  <div className="row">
                    <h3 style={{ margin: 0 }}>Documents</h3>
                    <span className="spacer" />
                    <input type="search" placeholder="Filter by filename…" value={docSearch} onChange={(e) => setDocSearch(e.target.value)} style={{ maxWidth: 210 }} aria-label="Filter documents" />
                  </div>
                  {docs.filter((d) => !docSearch || d.filename.toLowerCase().includes(docSearch.toLowerCase())).length === 0 ? (
                    <EmptyState title="No documents" hint="Upload files or ingest a URL. Processing runs in the background and progress shows above." />
                  ) : (
                    <div className="table-wrap" style={{ marginTop: 10 }}>
                      <table className="data">
                        <thead><tr><th>File</th><th>Status</th><th>Chunks</th><th>Size</th><th /></tr></thead>
                        <tbody>
                          {docs.filter((d) => !docSearch || d.filename.toLowerCase().includes(docSearch.toLowerCase())).map((doc) => (
                            <tr key={doc.id}>
                              <td>
                                <button className="btn btn-ghost btn-sm" style={{ paddingLeft: 0 }} onClick={() => openDoc(doc)}>
                                  <FileText size={15} /> {doc.filename}
                                </button>
                                <div className="muted small">{fmtDate(doc.created_at)}{doc.source_url ? ` · ${doc.source_url.slice(0, 40)}` : ""}</div>
                                {doc.error && <div className="small" style={{ color: "var(--danger)" }}>{doc.error}</div>}
                              </td>
                              <td><Badge tone={statusTone(doc.status)}>{doc.status}</Badge>{doc.version > 1 && <div className="muted small">v{doc.version}</div>}</td>
                              <td>{doc.chunk_count}</td>
                              <td>{fmtBytes(doc.size_bytes)}</td>
                              <td>
                                <div className="row">
                                  {doc.status === "failed" && (
                                    <button className="icon-btn" title="Retry ingestion" onClick={async () => { await post(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${doc.kb_id}/documents/${doc.id}/retry`); toast("Retry queued"); await loadDocs(doc.kb_id); }}>
                                      <RefreshCw size={16} />
                                    </button>
                                  )}
                                  <button className="icon-btn" title="Replace file (new version)" onClick={() => { setSelectedDoc(doc); replaceRef.current?.click(); }}>
                                    <Upload size={16} />
                                  </button>
                                  <button className="icon-btn danger" title="Delete document" onClick={async () => {
                                    if (await confirm(`Delete "${doc.filename}"? Its chunks will stop being retrievable immediately.`)) {
                                      await del(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${doc.kb_id}/documents/${doc.id}`);
                                      toast("Document deleted");
                                      await loadDocs(doc.kb_id);
                                      if (selectedDoc?.id === doc.id) setSelectedDoc(null);
                                    }
                                  }}>
                                    <Trash2 size={16} />
                                  </button>
                                </div>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                  <input ref={replaceRef} type="file" hidden accept=".pdf,.docx,.txt,.md,.csv,.json,.html,.htm,.zip" onChange={async (e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (!file || !selectedDoc) return;
                    try {
                      const form = new FormData();
                      form.append("file", file);
                      await fetch(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${selectedDoc.kb_id}/documents/${selectedDoc.id}/replace`, {
                        method: "POST",
                        body: form,
                        headers: { Authorization: `Bearer ${localStorage.getItem("rag_studio_access_token") || ""}` },
                      });
                      toast("Replacement queued as a new version");
                      await loadDocs(selectedDoc.kb_id);
                    } catch (err: any) {
                      toast(err?.message || "Replace failed", "error");
                    }
                  }} />
                </section>
              </div>

              {selectedDoc && (
                <section className="card">
                  <div className="row">
                    <h3 style={{ margin: 0 }}>Chunk inspector — {selectedDoc.filename}</h3>
                    <span className="spacer" />
                    <span className="muted small">{chunkTotal} chunks · sha {selectedDoc.sha256?.slice(0, 10)}…</span>
                    <button className="icon-btn" aria-label="Close inspector" onClick={() => setSelectedDoc(null)}>✕</button>
                  </div>
                  <div className="row" style={{ marginTop: 10 }}>
                    <Search size={16} />
                    <input type="search" placeholder="Search chunk text…" value={chunkQuery} onChange={(e) => setChunkQuery(e.target.value)}
                      onKeyDown={async (e) => { if (e.key === "Enter") await loadChunks(selectedDoc, chunkQuery); }} aria-label="Search chunks" />
                    <button className="btn btn-sm" onClick={() => loadChunks(selectedDoc, chunkQuery)}>Search</button>
                  </div>
                  {previewText && (
                    <details className="json-view" style={{ marginTop: 12 }}>
                      <summary>Extracted text preview</summary>
                      <pre style={{ whiteSpace: "pre-wrap" }}>{previewText}</pre>
                    </details>
                  )}
                  <div className="stack" style={{ marginTop: 12 }}>
                    {chunks.length === 0 && <p className="muted">No chunks match. If ingestion is still running, wait for the document status to become ready.</p>}
                    {chunks.map((chunk) => (
                      <div key={chunk.id} className="source-card" style={{ marginBottom: 0 }}>
                        <div className="row-wrap">
                          <Badge>{chunk.kind}</Badge>
                          <span className="mono muted">#{chunk.index}</span>
                          {chunk.page ? <span className="small muted">page {chunk.page}</span> : null}
                          {chunk.section ? <span className="small muted">{chunk.section}</span> : null}
                          <span className="mono muted">{chunk.chunk_id}</span>
                          {chunk.has_embedding ? <Badge tone="success">embedded</Badge> : <Badge>no embedding</Badge>}
                        </div>
                        <p style={{ color: "var(--text)", whiteSpace: "pre-wrap" }}>{chunk.text}</p>
                      </div>
                    ))}
                  </div>
                </section>
              )}
            </>
          )}
        </>
      )}

      {showKbForm && (
        <Modal title={editingKb ? "Edit knowledge base" : "New knowledge base"} onClose={() => setShowKbForm(false)} wide>
          <form onSubmit={saveKb}>
            <div className="form-grid">
              <Field label="Name"><input type="text" required value={kbForm.name} onChange={(e) => setKbForm({ ...kbForm, name: e.target.value })} /></Field>
              <Field label="Embedding model">
                <select value={kbForm.embedding_model_id} onChange={(e) => setKbForm({ ...kbForm, embedding_model_id: e.target.value })}>
                  <option value="">Workspace default embedding model</option>
                  {models.filter((m) => m.role === "embedding").map((m) => <option key={m.id} value={m.id}>{m.display_name || m.model_id}</option>)}
                </select>
              </Field>
              <Field label="Vector store">
                <select value={kbForm.vector_store} onChange={(e) => setKbForm({ ...kbForm, vector_store: e.target.value })}>
                  {vectorStores.map((v) => <option key={v.name} value={v.name} disabled={v.name === "chroma"}>{v.name}{v.available ? "" : " (unavailable)"}</option>)}
                </select>
              </Field>
              <Field label="Chunking strategy" hint={STRATEGY_HINTS[kbForm.strategy]}>
                <select value={kbForm.strategy} onChange={(e) => setKbForm({ ...kbForm, strategy: e.target.value })}>
                  {strategies.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
              </Field>
              <Field label="Chunk size (chars)"><input type="number" min={100} max={20000} value={kbForm.chunk_size} onChange={(e) => setKbForm({ ...kbForm, chunk_size: e.target.value })} /></Field>
              <Field label="Chunk overlap (chars)"><input type="number" min={0} max={5000} value={kbForm.chunk_overlap} onChange={(e) => setKbForm({ ...kbForm, chunk_overlap: e.target.value })} /></Field>
            </div>
            <Field label="Description"><textarea value={kbForm.description} onChange={(e) => setKbForm({ ...kbForm, description: e.target.value })} /></Field>
            <div className="row-actions">
              <button className="btn btn-primary" type="submit">{editingKb ? "Save changes" : "Create knowledge base"}</button>
              <button className="btn" type="button" onClick={() => setShowKbForm(false)}>Cancel</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
