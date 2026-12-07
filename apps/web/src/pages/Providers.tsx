import React, { useEffect, useState } from "react";
import { KeyRound, Plug, Plus, RefreshCw, Search, Star, Trash2 } from "lucide-react";
import { del, get, patch, post } from "../api";
import { Badge, EmptyState, ErrorBox, Field, Modal, Skeleton, statusTone, useConfirm } from "../components/ui";
import { type PageProps, parseJsonObject } from "../types";

interface ProviderForm {
  name: string;
  type: string;
  base_url: string;
  api_key: string;
  timeout_s: string;
}

const emptyForm: ProviderForm = { name: "", type: "openai_compatible", base_url: "", api_key: "", timeout_s: "60" };

export default function ProvidersPage({ workspaceId, toast }: PageProps) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [providers, setProviders] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [types, setTypes] = useState<any[]>([]);
  const [form, setForm] = useState<ProviderForm>(emptyForm);
  const [editing, setEditing] = useState<any>(null);
  const [showForm, setShowForm] = useState(false);
  const [health, setHealth] = useState<Record<string, any>>({});
  const [discovered, setDiscovered] = useState<Record<string, any[]>>({});
  const [selected, setSelected] = useState<Record<string, string[]>>({});
  const [modelForm, setModelForm] = useState({ provider_id: "", model_id: "", role: "chat", display_name: "" });
  const [paramsDraft, setParamsDraft] = useState<Record<string, string>>({});
  const { confirm, dialog } = useConfirm();

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const [ps, ms, ts] = await Promise.all([
        get(`/api/v1/workspaces/${workspaceId}/providers`),
        get(`/api/v1/workspaces/${workspaceId}/models`),
        get(`/api/v1/providers/types`),
      ]);
      setProviders(ps);
      setModels(ms);
      setTypes(ts);
    } catch (err: any) {
      setError(err?.message || "Failed to load providers");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId]);

  const typeInfo = (type: string) => types.find((t) => t.type === type);

  async function saveProvider(event: React.FormEvent) {
    event.preventDefault();
    try {
      if (editing) {
        const payload: any = { name: form.name, base_url: form.base_url || null, timeout_s: Number(form.timeout_s) || 60 };
        if (form.api_key) payload.api_key = form.api_key;
        await patch(`/api/v1/workspaces/${workspaceId}/providers/${editing.id}`, payload);
        toast("Provider updated");
      } else {
        await post(`/api/v1/workspaces/${workspaceId}/providers`, {
          name: form.name,
          type: form.type,
          base_url: form.base_url || null,
          api_key: form.api_key || null,
          timeout_s: Number(form.timeout_s) || 60,
        });
        toast("Provider added (key encrypted at rest)");
      }
      setShowForm(false);
      setEditing(null);
      setForm(emptyForm);
      await load();
    } catch (err: any) {
      toast(err?.message || "Failed to save provider", "error");
    }
  }

  async function testConnection(provider: any) {
    setHealth((h) => ({ ...h, [provider.id]: { ok: null, detail: "Testing…" } }));
    try {
      const result = await post(`/api/v1/workspaces/${workspaceId}/providers/${provider.id}/test-connection`);
      setHealth((h) => ({ ...h, [provider.id]: result }));
      toast(result.ok ? `Connected: ${result.detail}` : `Health check: ${result.detail}`, result.ok ? "success" : "error");
    } catch (err: any) {
      setHealth((h) => ({ ...h, [provider.id]: { ok: false, detail: err?.message } }));
    }
  }

  async function discover(provider: any) {
    try {
      const rows = await get<any[]>(`/api/v1/workspaces/${workspaceId}/providers/${provider.id}/discover-models`);
      setDiscovered((d) => ({ ...d, [provider.id]: rows }));
      setSelected((s) => ({ ...s, [provider.id]: rows.map((r) => r.id) }));
      toast(`Discovered ${rows.length} model(s)`);
    } catch (err: any) {
      toast(err?.message || "Discovery failed", "error");
    }
  }

  async function importSelected(provider: any) {
    const ids = selected[provider.id] || [];
    const rows = (discovered[provider.id] || []).filter((r) => ids.includes(r.id));
    if (!rows.length) return;
    try {
      const created = await post<any[]>(`/api/v1/workspaces/${workspaceId}/providers/${provider.id}/import-models`, { models: rows });
      toast(`Imported ${created.length} model(s)`);
      await load();
    } catch (err: any) {
      toast(err?.message || "Import failed", "error");
    }
  }

  async function createModel(event: React.FormEvent) {
    event.preventDefault();
    try {
      await post(`/api/v1/workspaces/${workspaceId}/models`, {
        provider_id: modelForm.provider_id,
        model_id: modelForm.model_id,
        role: modelForm.role,
        display_name: modelForm.display_name || null,
      });
      toast("Model registered");
      setModelForm({ provider_id: "", model_id: "", role: "chat", display_name: "" });
      await load();
    } catch (err: any) {
      toast(err?.message || "Failed to create model", "error");
    }
  }

  async function saveParams(model: any) {
    try {
      const params = parseJsonObject(paramsDraft[model.id] ?? JSON.stringify(model.params || {}, null, 2), "params");
      await patch(`/api/v1/workspaces/${workspaceId}/models/${model.id}`, { params });
      toast("Model params saved");
      await load();
    } catch (err: any) {
      toast(err?.message || "Invalid JSON", "error");
    }
  }

  if (loading) return <Skeleton rows={6} />;

  return (
    <div className="stack">
      {dialog}
      <ErrorBox error={error} />
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div>
          <h2>Providers</h2>
          <p>Connect your own AI providers. API keys are encrypted (AES-256-GCM) and never returned by the API.</p>
        </div>
        <button className="btn btn-primary" onClick={() => { setEditing(null); setForm(emptyForm); setShowForm(true); }}>
          <Plus size={16} /> Add provider
        </button>
      </div>

      {providers.length === 0 ? (
        <EmptyState title="No providers yet" hint="Add OpenAI, Anthropic, Gemini, Groq, OpenRouter, Ollama, Hugging Face, a custom OpenAI-compatible endpoint — or keep using the seeded keyless mock." />
      ) : (
        <div className="grid grid-2">
          {providers.map((provider) => {
            const info = typeInfo(provider.type);
            const healthRow = health[provider.id];
            const providerModels = models.filter((m) => m.provider_id === provider.id);
            return (
              <section className="card" key={provider.id}>
                <div className="row">
                  <Plug size={18} />
                  <strong>{provider.name}</strong>
                  <Badge>{info?.label || provider.type}</Badge>
                  {provider.api_key_set ? <Badge tone="success"><KeyRound size={12} /> key set</Badge> : <Badge>no key</Badge>}
                  <span className="spacer" />
                  <button className="icon-btn" title="Edit provider" onClick={() => { setEditing(provider); setForm({ name: provider.name, type: provider.type, base_url: provider.base_url || "", api_key: "", timeout_s: String(provider.timeout_s || 60) }); setShowForm(true); }}>✎</button>
                  <button
                    className="icon-btn danger"
                    title="Delete provider"
                    onClick={async () => {
                      if (await confirm(`Delete provider "${provider.name}" and its models?`)) {
                        await del(`/api/v1/workspaces/${workspaceId}/providers/${provider.id}`);
                        toast("Provider deleted");
                        await load();
                      }
                    }}
                  >
                    <Trash2 size={17} />
                  </button>
                </div>
                <dl className="kv" style={{ marginTop: 10 }}>
                  <dt>Base URL</dt><dd className="mono">{provider.base_url || "—"}</dd>
                  <dt>Timeout</dt><dd>{provider.timeout_s}s</dd>
                  <dt>Capabilities</dt>
                  <dd>{info ? Object.entries(info.capabilities || {}).filter(([, v]) => v).map(([k]) => k).join(", ") : "—"}</dd>
                </dl>
                {healthRow && (
                  <div className={`alert ${healthRow.ok === false ? "alert-error" : "alert-success"}`} style={{ marginTop: 10 }}>
                    {healthRow.detail}
                  </div>
                )}
                <div className="row-actions">
                  <button className="btn btn-sm" onClick={() => testConnection(provider)}><RefreshCw size={14} /> Test connection</button>
                  <button className="btn btn-sm" onClick={() => discover(provider)}><Search size={14} /> Discover models</button>
                </div>
                {providerModels.length > 0 && (
                  <div className="row-wrap" style={{ marginTop: 8 }}>
                    {providerModels.map((m) => <Badge key={m.id} tone={m.enabled ? "neutral" : "danger"}>{m.model_id} · {m.role}</Badge>)}
                  </div>
                )}
                {discovered[provider.id] && (
                  <div style={{ marginTop: 12 }}>
                    <strong className="small">Discovered models ({discovered[provider.id].length}) — choose which to import:</strong>
                    <div style={{ maxHeight: 180, overflowY: "auto", marginTop: 6 }}>
                      {discovered[provider.id].map((m: any) => (
                        <label className="check-row" key={`${m.role}-${m.id}`}>
                          <input
                            type="checkbox"
                            checked={(selected[provider.id] || []).includes(m.id)}
                            onChange={(e) => {
                              const ids = selected[provider.id] || [];
                              setSelected({ ...selected, [provider.id]: e.target.checked ? [...ids, m.id] : ids.filter((x) => x !== m.id) });
                            }}
                          />
                          <span className="mono">{m.id}</span> <Badge>{m.role}</Badge>
                        </label>
                      ))}
                    </div>
                    <button className="btn btn-primary btn-sm" onClick={() => importSelected(provider)}>Import selected</button>
                  </div>
                )}
              </section>
            );
          })}
        </div>
      )}

      <section className="card">
        <h3>Register a model manually</h3>
        <form onSubmit={createModel} className="form-grid">
          <Field label="Provider">
            <select required value={modelForm.provider_id} onChange={(e) => setModelForm({ ...modelForm, provider_id: e.target.value })}>
              <option value="">Select provider…</option>
              {providers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Field>
          <Field label="Role">
            <select value={modelForm.role} onChange={(e) => setModelForm({ ...modelForm, role: e.target.value })}>
              <option value="chat">Chat</option><option value="embedding">Embedding</option><option value="rerank">Rerank</option><option value="vision">Vision</option>
            </select>
          </Field>
          <Field label="Model identifier (provider-side)">
            <input type="text" required value={modelForm.model_id} onChange={(e) => setModelForm({ ...modelForm, model_id: e.target.value })} placeholder="e.g. gpt-4o-mini" />
          </Field>
          <Field label="Display name (optional)">
            <input type="text" value={modelForm.display_name} onChange={(e) => setModelForm({ ...modelForm, display_name: e.target.value })} />
          </Field>
          <div><button className="btn btn-primary" type="submit" disabled={!providers.length}>Register model</button></div>
        </form>
      </section>

      <section className="card">
        <h3>Model registry</h3>
        {models.length === 0 ? (
          <p className="muted">No models registered. Use discovery on a provider card, or register one manually above.</p>
        ) : (
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Model</th><th>Role</th><th>Provider</th><th>Default</th><th>Enabled</th><th>Params (JSON)</th><th /></tr></thead>
              <tbody>
                {models.map((m) => (
                  <tr key={m.id}>
                    <td><strong>{m.display_name || m.model_id}</strong><div className="mono muted">{m.model_id}{m.dim ? ` · dim ${m.dim}` : ""}</div></td>
                    <td><Badge>{m.role}</Badge></td>
                    <td>{providers.find((p) => p.id === m.provider_id)?.name || "—"}</td>
                    <td>{m.is_default ? <Badge tone="success">default</Badge> : <button className="btn btn-sm" onClick={async () => { await post(`/api/v1/workspaces/${workspaceId}/models/${m.id}/set-default`); toast("Default updated"); await load(); }}><Star size={13} /> Set default</button>}</td>
                    <td>
                      <button className="btn btn-sm" onClick={async () => { await patch(`/api/v1/workspaces/${workspaceId}/models/${m.id}`, { enabled: !m.enabled }); await load(); }}>
                        {m.enabled ? "Enabled" : "Disabled"}
                      </button>
                    </td>
                    <td style={{ minWidth: 220 }}>
                      <textarea
                        rows={2}
                        value={paramsDraft[m.id] ?? JSON.stringify(m.params || {}, null, 2)}
                        onChange={(e) => setParamsDraft({ ...paramsDraft, [m.id]: e.target.value })}
                      />
                      <button className="btn btn-sm" style={{ marginTop: 5 }} onClick={() => saveParams(m)}>Save params</button>
                    </td>
                    <td>
                      <button className="icon-btn danger" aria-label={`Delete ${m.model_id}`} onClick={async () => {
                        if (await confirm(`Delete model ${m.model_id}?`)) {
                          await del(`/api/v1/workspaces/${workspaceId}/models/${m.id}`);
                          toast("Model deleted");
                          await load();
                        }
                      }}><Trash2 size={16} /></button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {showForm && (
        <Modal title={editing ? "Edit provider" : "Add provider"} onClose={() => setShowForm(false)}>
          <form onSubmit={saveProvider}>
            <Field label="Name">
              <input type="text" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="My Groq" />
            </Field>
            {!editing && (
              <Field label="Provider type" hint="The OpenAI-compatible adapter covers OpenAI, Groq, OpenRouter, Ollama, Hugging Face routers and custom endpoints.">
                <select value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value, base_url: typeInfo(e.target.value)?.default_base_url || "" })}>
                  {types.map((t) => <option key={t.type} value={t.type}>{t.label}</option>)}
                </select>
              </Field>
            )}
            <Field label="Base URL (optional override)" hint={typeInfo(form.type)?.default_base_url ? `Default: ${typeInfo(form.type).default_base_url}` : "Required for custom endpoints"}>
              <input type="url" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} placeholder="https://api.example.com/v1" />
            </Field>
            <Field label={editing ? "API key (leave blank to keep existing)" : "API key"} hint="Encrypted at rest with AES-256-GCM. Never returned by the API.">
              <input type="password" autoComplete="off" value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} placeholder={editing ? "•••••••• (unchanged)" : "Paste key — stored encrypted"} />
            </Field>
            <Field label="Timeout (seconds)">
              <input type="number" min={1} max={600} value={form.timeout_s} onChange={(e) => setForm({ ...form, timeout_s: e.target.value })} />
            </Field>
            <div className="row-actions">
              <button className="btn btn-primary" type="submit">{editing ? "Save changes" : "Add provider"}</button>
              <button className="btn" type="button" onClick={() => setShowForm(false)}>Cancel</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
