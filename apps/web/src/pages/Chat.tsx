import React, { useEffect, useRef, useState } from "react";
import { Download, FileText, Plus, RefreshCw, Send, Trash2 } from "lucide-react";
import { del, get, post, streamChat } from "../api";
import { Badge, EmptyState, ErrorBox, Markdown, Modal, Skeleton, useConfirm } from "../components/ui";
import type { PageProps } from "../types";

interface Settings {
  kb_id: string;
  model_id: string;
  pipeline_id: string;
  strategy: string;
  top_k: string;
  rerank: boolean;
  rewrite: boolean;
  grounded_mode: string;
  temperature: string;
}

export default function ChatPage({ workspaceId, toast }: PageProps) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [kbs, setKbs] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [pipelines, setPipelines] = useState<any[]>([]);
  const [conversations, setConversations] = useState<any[]>([]);
  const [activeId, setActiveId] = useState("");
  const [messages, setMessages] = useState<any[]>([]);
  const [settings, setSettings] = useState<Settings>({ kb_id: "", model_id: "", pipeline_id: "", strategy: "hybrid", top_k: "5", rerank: false, rewrite: false, grounded_mode: "strict", temperature: "" });
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [draft, setDraft] = useState("");
  const [sources, setSources] = useState<any[]>([]);
  const [sourceTitle, setSourceTitle] = useState("Sources");
  const [showSettings, setShowSettings] = useState(false);
  const [previewDoc, setPreviewDoc] = useState<any>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const { confirm, dialog } = useConfirm();

  useEffect(() => {
    scroller();
  }, [messages, draft]);

  function scroller() {
    requestAnimationFrame(() => {
      const el = scrollRef.current;
      if (el) el.scrollTop = el.scrollHeight;
    });
  }

  const loadConversations = async () => {
    const rows = await get<any[]>(`/api/v1/workspaces/${workspaceId}/conversations`);
    setConversations(rows);
    return rows;
  };

  useEffect(() => {
    (async () => {
      setLoading(true);
      try {
        const [kbRows, modelRows, pipelineRows] = await Promise.all([
          get(`/api/v1/workspaces/${workspaceId}/knowledge-bases`),
          get(`/api/v1/workspaces/${workspaceId}/models`),
          get(`/api/v1/workspaces/${workspaceId}/rag-pipelines`),
        ]);
        setKbs(kbRows);
        setModels(modelRows);
        setPipelines(pipelineRows);
        setSettings((s) => ({ ...s, kb_id: s.kb_id || kbRows[0]?.id || "" }));
        await loadConversations();
      } catch (err: any) {
        setError(err?.message || "Failed to load chat");
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId]);

  async function openConversation(id: string) {
    setActiveId(id);
    setSources([]);
    try {
      const conv = await get<any>(`/api/v1/workspaces/${workspaceId}/conversations/${id}`);
      setMessages(conv.messages || []);
      if (conv.kb_id) setSettings((s) => ({ ...s, kb_id: conv.kb_id }));
      if (conv.model_id) setSettings((s) => ({ ...s, model_id: conv.model_id }));
    } catch (err: any) {
      toast(err?.message || "Failed to open conversation", "error");
    }
  }

  async function newConversation() {
    if (!settings.kb_id) {
      toast("Create a knowledge base first", "error");
      return;
    }
    try {
      const conv = await post<any>(`/api/v1/workspaces/${workspaceId}/conversations`, {
        kb_id: settings.kb_id,
        model_id: settings.model_id || null,
        title: "New conversation",
      });
      await loadConversations();
      setActiveId(conv.id);
      setMessages([]);
      setSources([]);
    } catch (err: any) {
      toast(err?.message || "Failed to create conversation", "error");
    }
  }

  async function ensureConversation(): Promise<string> {
    if (activeId) return activeId;
    const conv = await post<any>(`/api/v1/workspaces/${workspaceId}/conversations`, {
      kb_id: settings.kb_id,
      model_id: settings.model_id || null,
      title: "New conversation",
    });
    setActiveId(conv.id);
    await loadConversations();
    return conv.id;
  }

  async function showSourcesFor(message: any) {
    setSourceTitle(message.role === "assistant" ? "Sources for this answer" : "Citations");
    if (message.citations?.length) {
      setSources(message.citations.map((c: any) => ({
        chunk_id: c.chunk_id, kb_id: c.kb_id, document_id: c.document_id,
        filename: c.filename, page: c.page, section: c.section,
        text: c.sentence, score: null, supported: c.supported,
      })));
    }
    if (message.trace_id) {
      try {
        const trace = await get<any>(`/api/v1/workspaces/${workspaceId}/traces/${message.trace_id}`);
        if (trace.hits?.length) {
          setSources(trace.hits);
          setSourceTitle(`Retrieved evidence (${trace.hits.length})`);
        }
      } catch {
        /* citations already shown */
      }
    }
  }

  async function openPreview(source: any) {
    const kbId = source.kb_id || settings.kb_id;
    if (!kbId || !source.document_id) {
      toast("Preview is not available for this source", "error");
      return;
    }
    try {
      const data = await get<any>(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${kbId}/documents/${source.document_id}/preview`);
      setPreviewDoc({ filename: data.document?.filename || source.filename || "Document", text: data.text_preview || "", chunks: data.chunks || [] });
    } catch (err: any) {
      toast(err?.message || "Failed to load document preview", "error");
    }
  }

  async function send(event?: React.FormEvent) {
    event?.preventDefault();
    const content = input.trim();
    if (!content || sending) return;
    if (!settings.kb_id) {
      toast("Select a knowledge base first", "error");
      return;
    }
    setSending(true);
    setError("");
    setInput("");
    setDraft("");
    const optimistic = { id: `temp-${Date.now()}`, role: "user", content, citations: [] };
    setMessages((prev) => [...prev, optimistic]);
    try {
      const convId = await ensureConversation();
      const payload: any = {
        content,
        model_id: settings.model_id || undefined,
        kb_id: settings.kb_id,
        pipeline_id: settings.pipeline_id || undefined,
        temperature: settings.temperature === "" ? undefined : Number(settings.temperature),
        config: {
          strategy: settings.strategy,
          top_k: Number(settings.top_k) || 5,
          rerank: settings.rerank,
          rewrite_query: settings.rewrite,
          grounded_mode: settings.grounded_mode,
        },
      };
      const final = await streamChat(`/api/v1/workspaces/${workspaceId}/conversations/${convId}/messages/stream`, payload, {
        onHits: (hits) => {
          setSources(hits);
          setSourceTitle(`Retrieved evidence (${hits.length})`);
        },
        onToken: (text) => setDraft((d) => d + text),
      });
      setDraft("");
      const conv = await get<any>(`/api/v1/workspaces/${workspaceId}/conversations/${convId}`);
      setMessages(conv.messages || []);
      if (final?.hits) {
        setSources(final.hits);
        setSourceTitle(`Retrieved evidence (${final.hits.length})`);
      }
      await loadConversations();
      setActiveId(convId);
    } catch (err: any) {
      setMessages((prev) => prev.filter((m) => m.id !== optimistic.id));
      setError(err?.message || "Failed to send message");
      toast(err?.message || "Failed to send message", "error");
    } finally {
      setSending(false);
    }
  }

  async function regenerate(message: any) {
    if (!activeId || sending) return;
    setSending(true);
    try {
      const result = await post<any>(`/api/v1/workspaces/${workspaceId}/conversations/${activeId}/messages/${message.id}/regenerate`);
      setMessages((prev) => [...prev, result.user_message, result.assistant_message].filter((m, i, arr) => arr.findIndex((x) => x.id === m.id) === i));
      await showSourcesFor(result.assistant_message);
    } catch (err: any) {
      toast(err?.message || "Regeneration failed", "error");
    } finally {
      setSending(false);
    }
  }

  async function exportConversation() {
    if (!activeId) return;
    try {
      const token = localStorage.getItem("rag_studio_access_token") || "";
      const resp = await fetch(`/api/v1/workspaces/${workspaceId}/conversations/${activeId}/export?format=markdown`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${activeId}.md`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      toast("Export failed", "error");
    }
  }

  if (loading) return <Skeleton rows={6} />;

  const chatModels = models.filter((m) => m.role === "chat" && m.enabled);
  const lastAssistant = [...messages].reverse().find((m) => m.role === "assistant");

  return (
    <div className="stack">
      {dialog}
      <ErrorBox error={error} />
      <div className="chat-layout">
        <aside className="card">
          <div className="row">
            <strong>Conversations</strong>
            <span className="spacer" />
            <button className="btn btn-sm btn-primary" onClick={newConversation} disabled={!settings.kb_id}><Plus size={14} /> New</button>
          </div>
          <div className="conv-list" style={{ marginTop: 10 }}>
            {conversations.length === 0 && <p className="muted small">No conversations yet. Start one below.</p>}
            {conversations.map((conv) => (
              <div key={conv.id} className={`conv-item ${conv.id === activeId ? "active" : ""}`}>
                <button className="conv-open" onClick={() => openConversation(conv.id)} title={conv.title}>{conv.title}</button>
                <button className="icon-btn danger" aria-label="Delete conversation" onClick={async () => {
                  if (await confirm("Delete this conversation?")) {
                    await del(`/api/v1/workspaces/${workspaceId}/conversations/${conv.id}`);
                    await loadConversations();
                    if (activeId === conv.id) { setActiveId(""); setMessages([]); }
                  }
                }}><Trash2 size={15} /></button>
              </div>
            ))}
          </div>
        </aside>

        <section className="card" style={{ display: "flex", flexDirection: "column" }}>
          <div className="row-wrap">
            <select className="chat-select" aria-label="Knowledge base" value={settings.kb_id} onChange={(e) => setSettings({ ...settings, kb_id: e.target.value })}>
              <option value="">Select knowledge base…</option>
              {kbs.map((kb) => <option key={kb.id} value={kb.id}>{kb.name}</option>)}
            </select>
            <select className="chat-select" aria-label="Model" value={settings.model_id} onChange={(e) => setSettings({ ...settings, model_id: e.target.value })}>
              <option value="">Default chat model</option>
              {chatModels.map((m) => <option key={m.id} value={m.id}>{m.display_name || m.model_id}</option>)}
            </select>
            <select className="chat-select" aria-label="Pipeline" value={settings.pipeline_id} onChange={(e) => setSettings({ ...settings, pipeline_id: e.target.value })}>
              <option value="">No pipeline (KB config)</option>
              {pipelines.map((p) => <option key={p.id} value={p.id}>{p.name} v{p.current_version}</option>)}
            </select>
            <span className="spacer" />
            <button className="btn btn-sm" onClick={() => setShowSettings((v) => !v)}>Generation settings</button>
            <button className="btn btn-sm" onClick={exportConversation} disabled={!activeId}><Download size={14} /> Export</button>
          </div>
          {showSettings && (
            <div className="card" style={{ marginTop: 10, background: "var(--surface-2)", boxShadow: "none" }}>
              <div className="form-grid">
                <label className="field"><span className="field-label">Retrieval strategy</span>
                  <select value={settings.strategy} onChange={(e) => setSettings({ ...settings, strategy: e.target.value })}>
                    <option value="hybrid">Hybrid (BM25 + dense, RRF)</option><option value="dense">Dense only</option><option value="bm25">BM25 only</option>
                  </select>
                </label>
                <label className="field"><span className="field-label">Top K</span>
                  <input type="number" min={1} max={50} value={settings.top_k} onChange={(e) => setSettings({ ...settings, top_k: e.target.value })} />
                </label>
                <label className="field"><span className="field-label">Grounded mode</span>
                  <select value={settings.grounded_mode} onChange={(e) => setSettings({ ...settings, grounded_mode: e.target.value })}>
                    <option value="strict">Strict — abstain without supported evidence</option>
                    <option value="assisted">Assisted — keep only supported sentences</option>
                    <option value="general">General fallback — flagged in trace</option>
                  </select>
                </label>
                <label className="field"><span className="field-label">Temperature (optional)</span>
                  <input type="number" step="0.1" min={0} max={2} value={settings.temperature} onChange={(e) => setSettings({ ...settings, temperature: e.target.value })} placeholder="Model default" />
                </label>
              </div>
              <label className="check-row"><input type="checkbox" checked={settings.rerank} onChange={(e) => setSettings({ ...settings, rerank: e.target.checked })} /> Rerank retrieved passages</label>
              <label className="check-row"><input type="checkbox" checked={settings.rewrite} onChange={(e) => setSettings({ ...settings, rewrite: e.target.checked })} /> Rewrite query before retrieval</label>
            </div>
          )}

          <div className="messages" ref={scrollRef} style={{ marginTop: 14 }} aria-live="polite">
            {messages.length === 0 && !draft && (
              <EmptyState title="Ask a question about your documents" hint="Answers are grounded in retrieved passages with chunk-level citations. Switch to General fallback in settings to allow uncited general knowledge (flagged in traces)." />
            )}
            {messages.map((msg) => (
              <div key={msg.id} className={`msg ${msg.role === "user" ? "user" : ""}`}>
                <div className="msg-avatar" aria-hidden="true">{msg.role === "user" ? "You" : "AI"}</div>
                <div className="msg-body">
                  {msg.role === "assistant" ? <Markdown text={msg.content} /> : <p style={{ margin: 0 }}>{msg.content}</p>}
                  {msg.role === "assistant" && (
                    <div className="msg-meta">
                      {msg.citations?.length ? (
                        <Badge tone={msg.citations.every((c: any) => c.supported) ? "success" : msg.citations.some((c: any) => c.supported) ? "warning" : "danger"}>
                          {msg.citations.filter((c: any) => c.supported).length}/{msg.citations.length} citations supported
                        </Badge>
                      ) : <Badge>no citations</Badge>}
                      <button className="btn btn-sm btn-ghost" onClick={() => showSourcesFor(msg)}>View sources</button>
                      {msg.id === lastAssistant?.id && (
                        <button className="btn btn-sm btn-ghost" onClick={() => regenerate(msg)} disabled={sending}><RefreshCw size={13} /> Regenerate</button>
                      )}
                      {msg.trace_id && <span className="muted small mono">trace {msg.trace_id.slice(0, 8)}…</span>}
                    </div>
                  )}
                </div>
              </div>
            ))}
            {draft && (
              <div className="msg">
                <div className="msg-avatar" aria-hidden="true">AI</div>
                <div className="msg-body"><Markdown text={draft} /><span className="muted small">streaming…</span></div>
              </div>
            )}
            {sending && !draft && <p className="muted small">Retrieving evidence and generating…</p>}
          </div>

          <form onSubmit={send} className="chat-input-row">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
              placeholder={settings.kb_id ? "Ask about your documents… (Enter to send)" : "Select a knowledge base first"}
              disabled={!settings.kb_id || sending}
              aria-label="Message"
            />
            <button className="btn btn-primary" type="submit" disabled={!settings.kb_id || sending || !input.trim()}>
              <Send size={16} /> Send
            </button>
          </form>
        </section>

        <aside className="card sources-col">
          <h3>{sourceTitle}</h3>
          {sources.length === 0 ? (
            <p className="muted small">Retrieved passages and their scores will appear here. Click “View sources” on any answer to inspect its evidence trail.</p>
          ) : (
            sources.map((s: any, i: number) => (
              <div key={`${s.chunk_id || i}-${i}`} className="source-card">
                <div className="row-wrap">
                  <FileText size={14} />
                  <strong className="small">{s.filename || s.document_id || "document"}</strong>
                  {s.page ? <Badge>page {s.page}</Badge> : null}
                  {typeof s.score === "number" ? <Badge>score {Number(s.score).toFixed(3)}</Badge> : null}
                  {typeof s.rerank_score === "number" ? <Badge tone="success">rerank {Number(s.rerank_score).toFixed(3)}</Badge> : null}
                  {typeof s.supported === "boolean" ? <Badge tone={s.supported ? "success" : "danger"}>{s.supported ? "supported" : "unsupported"}</Badge> : null}
                </div>
                {s.section ? <div className="muted small" style={{ marginTop: 3 }}>{s.section}</div> : null}
                <p>{(s.text || s.sentence || "").slice(0, 420)}</p>
                {s.chunk_id && <div className="mono muted small" style={{ marginTop: 4 }}>[{s.chunk_id}]</div>}
                {s.document_id && (
                  <div style={{ marginTop: 6 }}>
                    <button className="btn btn-sm btn-ghost" onClick={() => openPreview(s)}>Preview document</button>
                  </div>
                )}
              </div>
            ))
          )}
        </aside>
      </div>

      {previewDoc && (
        <Modal title={previewDoc.filename} onClose={() => setPreviewDoc(null)} wide>
          <p className="muted small">{previewDoc.chunks?.length || 0} chunks ingested from this document.</p>
          <pre className="mono" style={{ whiteSpace: "pre-wrap", maxHeight: 420, overflowY: "auto", background: "var(--surface-2)", padding: 12, borderRadius: 8 }}>
            {previewDoc.text || "(no extracted text)"}
          </pre>
        </Modal>
      )}
    </div>
  );
}
