import React, { useEffect, useState } from "react";
import { Copy, Download, KeyRound, Plus, Trash2, Webhook as WebhookIcon } from "lucide-react";
import { del, get, patch, post } from "../api";
import { Badge, EmptyState, ErrorBox, Field, Skeleton, statusTone, useConfirm } from "../components/ui";
import { fmtDate, type PageProps } from "../types";

interface OwnProps extends PageProps {
  confirm: (message: string) => Promise<boolean>;
  onWorkspacesChanged: () => Promise<any>;
  onWorkspaceDeleted: () => Promise<void>;
  user: any;
}

export default function PlatformPage(props: OwnProps) {
  const { workspaceId, toast, user, onWorkspacesChanged, onWorkspaceDeleted } = props;
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [apiKeys, setApiKeys] = useState<any[]>([]);
  const [webhooks, setWebhooks] = useState<any[]>([]);
  const [deliveries, setDeliveries] = useState<any[]>([]);
  const [usage, setUsage] = useState<any>(null);
  const [audit, setAudit] = useState<any[]>([]);
  const [members, setMembers] = useState<any[]>([]);
  const [workspace, setWorkspace] = useState<any>(null);
  const [keyForm, setKeyForm] = useState({ name: "", scopes: ["read"] as string[] });
  const [newKeyPlaintext, setNewKeyPlaintext] = useState("");
  const [hookForm, setHookForm] = useState({ url: "", events: "ingestion.completed,ingestion.failed", secret: "" });
  const [invite, setInvite] = useState({ email: "", role: "member" });
  const [wsName, setWsName] = useState("");
  const [profileName, setProfileName] = useState(user?.name || "");

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const [keys, hooks, usageData, wsData] = await Promise.all([
        get<any[]>(`/api/v1/workspaces/${workspaceId}/api-keys`).catch(() => []),
        get<any[]>(`/api/v1/workspaces/${workspaceId}/webhooks`).catch(() => []),
        get<any>(`/api/v1/workspaces/${workspaceId}/usage`),
        get<any>(`/api/v1/workspaces/${workspaceId}`).catch(() => null),
      ]);
      setApiKeys(keys);
      setWebhooks(hooks);
      setUsage(usageData);
      setWorkspace(wsData);
      setWsName(wsData?.name || "");
      const [memberRows, auditRows] = await Promise.all([
        get<any[]>(`/api/v1/workspaces/${workspaceId}/members`).catch(() => []),
        get<any[]>(`/api/v1/workspaces/${workspaceId}/audit-logs`).catch(() => []),
      ]);
      setMembers(memberRows);
      setAudit(auditRows);
    } catch (err: any) {
      setError(err?.message || "Failed to load");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId]);

  async function createKey(event: React.FormEvent) {
    event.preventDefault();
    try {
      const row = await post<any>(`/api/v1/workspaces/${workspaceId}/api-keys`, { name: keyForm.name, scopes: keyForm.scopes });
      setNewKeyPlaintext(row.api_key);
      toast("API key created — copy it now, it is shown only once");
      setKeyForm({ name: "", scopes: ["read"] });
      await load();
    } catch (err: any) {
      toast(err?.message || "Failed to create API key", "error");
    }
  }

  async function createWebhook(event: React.FormEvent) {
    event.preventDefault();
    try {
      await post(`/api/v1/workspaces/${workspaceId}/webhooks`, {
        url: hookForm.url,
        events: hookForm.events.split(",").map((s) => s.trim()).filter(Boolean),
        secret: hookForm.secret || null,
      });
      toast("Webhook created");
      setHookForm({ url: "", events: "ingestion.completed,ingestion.failed", secret: "" });
      await load();
    } catch (err: any) {
      toast(err?.message || "Failed to create webhook", "error");
    }
  }

  async function loadDeliveries(hook: any) {
    try {
      const rows = await get<any[]>(`/api/v1/workspaces/${workspaceId}/webhooks/${hook.id}/deliveries`);
      setDeliveries(rows);
    } catch (err: any) {
      toast(err?.message || "Failed to load deliveries", "error");
    }
  }

  async function exportWorkspace() {
    try {
      const data = await post<any>(`/api/v1/workspaces/${workspaceId}/export`);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${workspaceId}-export.json`;
      a.click();
      URL.revokeObjectURL(url);
      toast("Workspace exported (provider credentials excluded)");
    } catch (err: any) {
      toast(err?.message || "Export failed", "error");
    }
  }

  if (loading) return <Skeleton rows={6} />;

  const toggleScope = (scope: string) =>
    setKeyForm((f) => ({ ...f, scopes: f.scopes.includes(scope) ? f.scopes.filter((s) => s !== scope) : [...f.scopes, scope] }));

  return (
    <div className="stack">
      <ErrorBox error={error} />
      <div className="grid grid-2" style={{ alignItems: "start" }}>
        <section className="card">
          <h3><KeyRound size={16} /> API keys</h3>
          <p className="muted small">Keys are scoped (read/write/admin), hashed at rest, and usable via the <code>X-API-Key</code> header or <code>Authorization: Bearer rsk_…</code>. Full docs: <a href="/api/docs" target="_blank" rel="noreferrer">OpenAPI</a>.</p>
          {newKeyPlaintext && (
            <div className="alert alert-success">
              <span className="mono" style={{ wordBreak: "break-all" }}>{newKeyPlaintext}</span>
              <button className="icon-btn" aria-label="Copy API key" onClick={() => { navigator.clipboard.writeText(newKeyPlaintext); toast("Copied"); }}><Copy size={15} /></button>
            </div>
          )}
          <form onSubmit={createKey}>
            <Field label="Key name"><input type="text" required value={keyForm.name} onChange={(e) => setKeyForm({ ...keyForm, name: e.target.value })} /></Field>
            <div className="row-wrap">
              {["read", "write", "admin"].map((scope) => (
                <label key={scope} className="check-row">
                  <input type="checkbox" checked={keyForm.scopes.includes(scope)} onChange={() => toggleScope(scope)} /> {scope}
                </label>
              ))}
            </div>
            <button className="btn btn-primary btn-sm"><Plus size={14} /> Create key</button>
          </form>
          <div className="table-wrap" style={{ marginTop: 12 }}>
            <table className="data">
              <thead><tr><th>Name</th><th>Prefix</th><th>Scopes</th><th>Last used</th><th /></tr></thead>
              <tbody>
                {apiKeys.map((k) => (
                  <tr key={k.id}>
                    <td>{k.name}{k.revoked ? <Badge tone="danger">revoked</Badge> : null}</td>
                    <td className="mono">{k.prefix}…</td>
                    <td>{(k.scopes || []).join(", ")}</td>
                    <td className="muted small">{fmtDate(k.last_used_at)}</td>
                    <td>{!k.revoked && (
                      <button className="icon-btn danger" aria-label="Revoke key" onClick={async () => {
                        if (await props.confirm(`Revoke API key "${k.name}"?`)) {
                          await del(`/api/v1/workspaces/${workspaceId}/api-keys/${k.id}`);
                          toast("Key revoked");
                          await load();
                        }
                      }}><Trash2 size={15} /></button>
                    )}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {apiKeys.length === 0 && <p className="muted small">No API keys yet.</p>}
          </div>
          <details className="json-view" style={{ marginTop: 12 }}>
            <summary>Example: ask via API</summary>
            <pre>{`curl -X POST ${window.location.origin}/api/v1/workspaces/${workspaceId}/rag/ask \\
  -H "X-API-Key: rsk_..." -H "Content-Type: application/json" \\
  -d '{"kb_id": "<kb-id>", "query": "What does the evidence say?"}'`}</pre>
          </details>
        </section>

        <section className="card">
          <h3><WebhookIcon size={16} /> Webhooks</h3>
          <p className="muted small">Events include ingestion and evaluation lifecycle changes. Deliveries are HMAC-SHA256 signed when a secret is set (<code>X-RAG-Studio-Signature</code>) and every attempt is recorded.</p>
          <form onSubmit={createWebhook}>
            <Field label="Endpoint URL"><input type="url" required value={hookForm.url} onChange={(e) => setHookForm({ ...hookForm, url: e.target.value })} placeholder="https://example.com/hooks/rag-studio" /></Field>
            <div className="form-grid">
              <Field label="Events (comma-separated)"><input type="text" value={hookForm.events} onChange={(e) => setHookForm({ ...hookForm, events: e.target.value })} className="mono" /></Field>
              <Field label="Signing secret (optional)"><input type="password" autoComplete="off" value={hookForm.secret} onChange={(e) => setHookForm({ ...hookForm, secret: e.target.value })} /></Field>
            </div>
            <button className="btn btn-primary btn-sm"><Plus size={14} /> Add webhook</button>
          </form>
          <div className="stack" style={{ gap: 8, marginTop: 12 }}>
            {webhooks.map((hook) => (
              <div key={hook.id} className="source-card" style={{ marginBottom: 0 }}>
                <div className="row">
                  <strong className="small mono" style={{ wordBreak: "break-all" }}>{hook.url}</strong>
                  <span className="spacer" />
                  <Badge tone={hook.active ? "success" : "danger"}>{hook.active ? "active" : "inactive"}</Badge>
                </div>
                <div className="muted small">{(hook.events || []).join(", ")}{hook.secret_set ? " · signed" : ""}</div>
                <div className="row-actions">
                  <button className="btn btn-sm" onClick={async () => {
                    try {
                      const delivery = await post<any>(`/api/v1/workspaces/${workspaceId}/webhooks/${hook.id}/test`);
                      toast(`Test delivery: ${delivery.status}${delivery.response_code ? ` (${delivery.response_code})` : ""}`);
                      await loadDeliveries(hook);
                    } catch (err: any) {
                      toast(err?.message || "Test delivery failed", "error");
                    }
                  }}>Send test</button>
                  <button className="btn btn-sm" onClick={() => loadDeliveries(hook)}>Deliveries</button>
                </div>
              </div>
            ))}
            {webhooks.length === 0 && <p className="muted small">No webhooks configured.</p>}
          </div>
          {deliveries.length > 0 && (
            <div className="table-wrap" style={{ marginTop: 12 }}>
              <table className="data">
                <thead><tr><th>Event</th><th>Status</th><th>HTTP</th><th>Attempts</th></tr></thead>
                <tbody>
                  {deliveries.map((d) => (
                    <tr key={d.id}><td className="mono small">{d.event}</td><td><Badge tone={statusTone(d.status === "delivered" ? "completed" : d.status)}>{d.status}</Badge></td><td>{d.response_code ?? "—"}</td><td>{d.attempts}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      <section className="card">
        <h3>Usage</h3>
        <div className="grid grid-3">
          <div className="card stat-card" style={{ boxShadow: "none" }}><div className="stat-value">{usage?.total?.requests ?? 0}</div><div className="stat-label">Recorded operations</div></div>
          <div className="card stat-card" style={{ boxShadow: "none" }}><div className="stat-value">{usage?.total?.tokens ?? 0}</div><div className="stat-label">Tokens</div></div>
          <div className="card stat-card" style={{ boxShadow: "none" }}><div className="stat-value">${Number(usage?.total?.cost_usd || 0).toFixed(4)}</div><div className="stat-label">Estimated cost</div></div>
        </div>
        <p className="muted small" style={{ marginTop: 8 }}>{usage?.note || ""}</p>
        <div className="form-grid" style={{ marginTop: 10 }}>
          <div>
            <strong className="small">By operation</strong>
            {Object.entries(usage?.by_operation || {}).map(([k, v]: any) => (
              <div key={k} className="row small"><span className="mono">{k}</span><span className="muted">{v.tokens} tokens · {v.requests} req</span></div>
            ))}
          </div>
          <div>
            <strong className="small">By model</strong>
            {Object.entries(usage?.by_model || {}).map(([k, v]: any) => (
              <div key={k} className="row small"><span className="mono">{k}</span><span className="muted">{v.tokens} tokens · {v.requests} req</span></div>
            ))}
          </div>
        </div>
      </section>

      <div className="grid grid-2" style={{ alignItems: "start" }}>
        <section className="card">
          <h3>Workspace settings</h3>
          <form onSubmit={async (e) => {
            e.preventDefault();
            try {
              await patch(`/api/v1/workspaces/${workspaceId}`, { name: wsName });
              toast("Workspace renamed");
              await onWorkspacesChanged();
              await load();
            } catch (err: any) {
              toast(err?.message || "Rename failed", "error");
            }
          }}>
            <Field label="Workspace name"><input type="text" value={wsName} onChange={(e) => setWsName(e.target.value)} /></Field>
            <button className="btn btn-primary btn-sm" type="submit">Save name</button>
          </form>

          <h3 style={{ marginTop: 18 }}>Members &amp; roles</h3>
          <form onSubmit={async (e) => {
            e.preventDefault();
            try {
              await post(`/api/v1/workspaces/${workspaceId}/members`, invite);
              toast("Member added");
              setInvite({ email: "", role: "member" });
              await load();
            } catch (err: any) {
              toast(err?.message || "Invite failed", "error");
            }
          }} className="row" style={{ marginBottom: 10 }}>
            <input type="email" required placeholder="colleague@example.com" value={invite.email} onChange={(e) => setInvite({ ...invite, email: e.target.value })} aria-label="Member email" />
            <select value={invite.role} onChange={(e) => setInvite({ ...invite, role: e.target.value })} style={{ maxWidth: 150 }} aria-label="Role">
              <option value="viewer">Viewer</option><option value="member">Member</option><option value="admin">Admin</option>
            </select>
            <button className="btn btn-sm btn-primary" type="submit">Add</button>
          </form>
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Member</th><th>Role</th><th /></tr></thead>
              <tbody>
                {members.map((m) => (
                  <tr key={m.id}>
                    <td>{m.name || m.email || m.user_id}<div className="muted small">{m.email}</div></td>
                    <td>
                      {m.role === "owner" ? <Badge tone="success">owner</Badge> : (
                        <select value={m.role} aria-label={`Role for ${m.email}`} style={{ maxWidth: 140 }} onChange={async (e) => {
                          await patch(`/api/v1/workspaces/${workspaceId}/members/${m.id}`, { role: e.target.value });
                          toast("Role updated");
                          await load();
                        }}>
                          <option value="viewer">Viewer</option><option value="member">Member</option><option value="admin">Admin</option>
                        </select>
                      )}
                    </td>
                    <td>{m.role !== "owner" && (
                      <button className="icon-btn danger" aria-label="Remove member" onClick={async () => {
                        if (await props.confirm(`Remove ${m.email} from this workspace?`)) {
                          await del(`/api/v1/workspaces/${workspaceId}/members/${m.id}`);
                          toast("Member removed");
                          await load();
                        }
                      }}><Trash2 size={15} /></button>
                    )}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h3 style={{ marginTop: 18 }}>Your profile</h3>
          <form onSubmit={async (e) => {
            e.preventDefault();
            try {
              await patch(`/api/v1/auth/me`, { name: profileName });
              toast("Profile updated");
            } catch (err: any) {
              toast(err?.message || "Update failed", "error");
            }
          }} className="row">
            <input type="text" value={profileName} onChange={(e) => setProfileName(e.target.value)} aria-label="Display name" />
            <button className="btn btn-sm" type="submit">Save</button>
          </form>

          <h3 style={{ marginTop: 18 }}>Data</h3>
          <div className="row-actions">
            <button className="btn btn-sm" onClick={exportWorkspace}><Download size={14} /> Export workspace (JSON, no credentials)</button>
            <button className="btn btn-sm btn-danger" onClick={async () => {
              if (await props.confirm(`Delete workspace "${workspace?.name}" permanently? This removes its knowledge bases, documents and traces.`)) {
                await del(`/api/v1/workspaces/${workspaceId}`);
                toast("Workspace deleted");
                await onWorkspaceDeleted();
              }
            }}>Delete workspace</button>
          </div>
        </section>

        <section className="card">
          <h3>Audit log</h3>
          {audit.length === 0 ? (
            <EmptyState title="No audit events visible" hint="Audit logging requires an admin/owner role. Actions such as provider changes, uploads and deletions are recorded here." />
          ) : (
            <div className="table-wrap">
              <table className="data">
                <thead><tr><th>Action</th><th>Resource</th><th>When</th></tr></thead>
                <tbody>
                  {audit.slice(0, 60).map((a) => (
                    <tr key={a.id}>
                      <td className="mono small">{a.action}</td>
                      <td className="muted small">{a.resource_type}</td>
                      <td className="muted small">{fmtDate(a.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
