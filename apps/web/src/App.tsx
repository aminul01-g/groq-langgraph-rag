import React, { useCallback, useEffect, useState } from "react";
import {
  BarChart3,
  BookOpen,
  Bot,
  Brain,
  Database,
  FlaskConical,
  KeyRound,
  LayoutDashboard,
  LogOut,
  MessageSquare,
  Moon,
  Plug,
  ScrollText,
  Settings as SettingsIcon,
  Sun,
  Workflow,
} from "lucide-react";
import { api, del, getToken, post, setToken } from "./api";
import { useConfirm, Toasts, ErrorBox, Field } from "./components/ui";
import OverviewPage from "./pages/Overview";
import ProvidersPage from "./pages/Providers";
import KnowledgePage from "./pages/Knowledge";
import ChatPage from "./pages/Chat";
import { PipelinesPage, TracesPage } from "./pages/Pipelines";
import EvaluationsPage from "./pages/Evaluations";
import { AgentsPage, GraphPage } from "./pages/AgentsGraph";
import InsightsPage from "./pages/Insights";
import PlatformPage from "./pages/Platform";

const NAV = [
  { key: "overview", label: "Overview", icon: LayoutDashboard },
  { key: "providers", label: "AI Providers & Models", icon: Plug },
  { key: "knowledge", label: "Knowledge Bases", icon: Database },
  { key: "chat", label: "Chat Workspace", icon: MessageSquare },
  { key: "pipelines", label: "RAG Pipelines", icon: Workflow },
  { key: "evaluations", label: "Evaluation Laboratory", icon: FlaskConical },
  { key: "agents", label: "Agents", icon: Bot },
  { key: "graph", label: "Knowledge Graph", icon: BookOpen },
  { key: "insights", label: "Knowledge Intelligence", icon: Brain },
  { key: "traces", label: "Execution Traces", icon: ScrollText },
  { key: "platform", label: "API, Usage & Settings", icon: KeyRound },
];

const PAGE_TITLES: Record<string, string> = {
  overview: "Overview",
  providers: "AI Providers & Models",
  knowledge: "Knowledge Bases & Documents",
  chat: "Chat Workspace",
  pipelines: "RAG Pipelines",
  evaluations: "Evaluation Laboratory",
  agents: "Agentic Knowledge Assistant",
  graph: "Knowledge Graph",
  insights: "Knowledge Intelligence",
  traces: "Execution Traces",
  platform: "API, Usage & Settings",
};

interface Toast {
  id: number;
  message: string;
  kind: "success" | "error";
}

export default function App() {
  const [user, setUser] = useState<any>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [workspaces, setWorkspaces] = useState<any[]>([]);
  const [workspaceId, setWorkspaceId] = useState<string>("");
  const [page, setPage] = useState("overview");
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [theme, setTheme] = useState<string>(localStorage.getItem("rag_studio_theme") || "light");
  const { confirm, dialog } = useConfirm();

  const toast = useCallback((message: string, kind: "success" | "error" = "success") => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev, { id, message, kind }]);
    setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), 4500);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("rag_studio_theme", theme);
  }, [theme]);

  const loadWorkspaces = useCallback(async () => {
    const rows = await api<any[]>("/api/v1/workspaces");
    setWorkspaces(rows);
    setWorkspaceId((prev) => {
      if (prev && rows.some((r) => (r.id || r.workspace?.id) === prev)) return prev;
      const first = rows[0];
      return first ? first.id || first.workspace?.id || "" : "";
    });
    return rows;
  }, []);

  useEffect(() => {
    (async () => {
      if (getToken()) {
        try {
          const me = await api("/api/v1/auth/me");
          setUser(me);
          await loadWorkspaces();
        } catch {
          setToken("");
        }
      }
      setAuthChecked(true);
    })();
  }, [loadWorkspaces]);

  const logout = async () => {
    try {
      await post("/api/v1/auth/logout");
    } catch {
      /* token cleared locally regardless */
    }
    setToken("");
    setUser(null);
    setWorkspaces([]);
    setWorkspaceId("");
  };

  if (!authChecked) {
    return (
      <div className="auth-wrap">
        <p className="muted">Loading RAG Studio…</p>
      </div>
    );
  }

  if (!user) {
    return (
      <>
        <AuthScreen
          onAuthed={async (u) => {
            setUser(u);
            await loadWorkspaces();
          }}
        />
        {dialog}
      </>
    );
  }

  const pageProps = { workspaceId, toast, navigate: setPage };

  return (
    <div className="app-shell">
      <Toasts toasts={toasts} />
      {dialog}
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">R</div>
          <div>
            <div className="brand-name">RAG Studio</div>
            <div className="brand-tag">Your Knowledge. Your Models.</div>
          </div>
        </div>
        <nav className="nav-list" aria-label="Primary">
          {NAV.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.key}
                className={`nav-item ${page === item.key ? "active" : ""}`}
                onClick={() => setPage(item.key)}
                aria-current={page === item.key ? "page" : undefined}
              >
                <Icon size={18} />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>
        <div className="sidebar-foot">
          <div className="user-chip-text small muted">
            Signed in as <strong>{user.name}</strong>
            <br />
            {user.email}
          </div>
          <button className="btn btn-ghost" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
            <span>{theme === "dark" ? "Light theme" : "Dark theme"}</span>
          </button>
          <button className="btn btn-ghost" onClick={logout}>
            <LogOut size={16} /> <span>Log out</span>
          </button>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <h1>{PAGE_TITLES[page]}</h1>
          <div className="spacer" />
          {workspaces.length === 0 ? (
            <span className="muted small">No workspace yet</span>
          ) : (
            <select
              className="ws-select"
              aria-label="Active workspace"
              value={workspaceId}
              onChange={(e) => setWorkspaceId(e.target.value)}
            >
              {workspaces.map((w: any) => {
                const ws = w.workspace || w;
                return (
                  <option key={ws.id} value={ws.id}>
                    {ws.name} ({w.role || ws.role || "member"})
                  </option>
                );
              })}
            </select>
          )}
        </header>
        <main className="page">
          {!workspaceId ? (
            <NoWorkspaceOnboarding
              user={user}
              toast={toast}
              onCreated={async () => {
                await loadWorkspaces();
                setPage("overview");
              }}
            />
          ) : page === "overview" ? (
            <OverviewPage {...pageProps} />
          ) : page === "providers" ? (
            <ProvidersPage {...pageProps} />
          ) : page === "knowledge" ? (
            <KnowledgePage {...pageProps} />
          ) : page === "chat" ? (
            <ChatPage {...pageProps} />
          ) : page === "pipelines" ? (
            <PipelinesPage {...pageProps} />
          ) : page === "evaluations" ? (
            <EvaluationsPage {...pageProps} />
          ) : page === "agents" ? (
            <AgentsPage {...pageProps} />
          ) : page === "graph" ? (
            <GraphPage {...pageProps} />
          ) : page === "insights" ? (
            <InsightsPage {...pageProps} />
          ) : page === "traces" ? (
            <TracesPage {...pageProps} />
          ) : (
            <PlatformPage {...pageProps} confirm={confirm} onWorkspacesChanged={loadWorkspaces} onWorkspaceDeleted={async () => { setWorkspaceId(""); await loadWorkspaces(); }} user={user} />
          )}
        </main>
      </div>
    </div>
  );
}

/**
 * Shown whenever the signed-in user has no workspace yet. This must be a
 * first-class screen (not a button that navigates elsewhere): every other
 * page needs a workspace id, so routing the user to Settings without a
 * workspace would loop forever with no way to create one.
 */
function NoWorkspaceOnboarding({
  user,
  toast,
  onCreated,
}: {
  user: any;
  toast: (message: string, kind?: "success" | "error") => void;
  onCreated: () => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [seedMock, setSeedMock] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await post("/api/v1/workspaces", { name: name.trim(), seed_mock_provider: seedMock });
      toast("Workspace created — welcome to RAG Studio");
      await onCreated();
    } catch (err: any) {
      setError(err?.message || "Failed to create workspace");
      toast(err?.message || "Failed to create workspace", "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ maxWidth: 520, margin: "40px auto" }}>
      <div className="card">
        <h2 style={{ marginTop: 0 }}>Create your first workspace</h2>
        <p className="muted">
          Welcome{user?.name ? `, ${user.name}` : ""}. A workspace holds your AI providers, knowledge bases,
          documents and traces — and keeps them private to you and the members you invite.
        </p>
        <ErrorBox error={error} />
        <form onSubmit={submit}>
          <Field label="Workspace name" hint="You can rename it later in Settings.">
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="My Knowledge Workspace"
              autoFocus
            />
          </Field>
          <label className="check-row">
            <input type="checkbox" checked={seedMock} onChange={(e) => setSeedMock(e.target.checked)} />
            Seed a keyless mock provider (chat + embeddings) so I can try everything immediately
          </label>
          <div className="row-actions">
            <button className="btn btn-primary" type="submit" disabled={busy || !name.trim()}>
              {busy ? "Creating…" : "Create workspace"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function AuthScreen({ onAuthed }: { onAuthed: (user: any) => Promise<void> }) {
  const [mode, setMode] = useState<"login" | "register">("register");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const path = mode === "register" ? "/api/v1/auth/register" : "/api/v1/auth/login";
      const payload = mode === "register" ? { name, email, password } : { email, password };
      const data = await post<any>(path, payload);
      setToken(data.access_token);
      await onAuthed(data.user);
    } catch (err: any) {
      setError(err?.message || "Authentication failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-wrap">
      <div className="card auth-card">
        <div className="brand" style={{ paddingLeft: 0 }}>
          <div className="brand-mark" aria-hidden="true">R</div>
          <div>
            <div className="brand-name">RAG Studio</div>
            <div className="brand-tag">Your Models. Your Retrieval Intelligence.</div>
          </div>
        </div>
        <h1>{mode === "register" ? "Create your account" : "Welcome back"}</h1>
        <p className="muted small" style={{ marginBottom: 16 }}>
          A provider-agnostic knowledge platform. Connect your own LLM providers, upload documents, and inspect every retrieval step.
        </p>
        <ErrorBox error={error} />
        <form onSubmit={submit}>
          {mode === "register" && (
            <label className="field">
              <span className="field-label">Name</span>
              <input type="text" value={name} onChange={(e) => setName(e.target.value)} required autoComplete="name" placeholder="Ada Lovelace" />
            </label>
          )}
          <label className="field">
            <span className="field-label">Email</span>
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" placeholder="you@example.com" />
          </label>
          <label className="field">
            <span className="field-label">Password</span>
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} autoComplete={mode === "register" ? "new-password" : "current-password"} placeholder="At least 8 characters" />
          </label>
          <button className="btn btn-primary" style={{ width: "100%" }} type="submit" disabled={busy}>
            {busy ? "Please wait…" : mode === "register" ? "Create account" : "Log in"}
          </button>
        </form>
        <div className="auth-switch">
          {mode === "register" ? (
            <>Already have an account? <button type="button" onClick={() => setMode("login")}>Log in</button></>
          ) : (
            <>New to RAG Studio? <button type="button" onClick={() => setMode("register")}>Create account</button></>
          )}
        </div>
        <p className="auth-switch small">Demo tip: register, create a workspace — a keyless mock provider is seeded so you can try the full workflow immediately, then add your own provider keys.</p>
      </div>
    </div>
  );
}

// re-export for page modules that want the confirm helper type
export { SettingsIcon, BarChart3 };
export { del };
