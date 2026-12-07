import React, { useMemo, useState } from "react";
import { AlertCircle, CheckCircle2, Loader2, X } from "lucide-react";

export function cx(...parts: Array<string | false | undefined>) {
  return parts.filter(Boolean).join(" ");
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="loading-row" role="status">
      <Loader2 className="spin" size={18} /> <span>{label}</span>
    </div>
  );
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="skeleton-wrap" aria-hidden="true">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="skeleton" style={{ width: `${96 - i * 9}%` }} />
      ))}
    </div>
  );
}

export function EmptyState({ title, hint, action }: { title: string; hint?: string; action?: React.ReactNode }) {
  return (
    <div className="empty-state">
      <strong>{title}</strong>
      {hint ? <p>{hint}</p> : null}
      {action}
    </div>
  );
}

export function ErrorBox({ error }: { error: string }) {
  if (!error) return null;
  return (
    <div className="alert alert-error" role="alert">
      <AlertCircle size={16} /> <span>{error}</span>
    </div>
  );
}

export function Toasts({ toasts }: { toasts: Array<{ id: number; message: string; kind: string }> }) {
  return (
    <div className="toast-stack" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={cx("toast", t.kind === "error" ? "toast-error" : "toast-ok")}>
          {t.kind === "error" ? <AlertCircle size={16} /> : <CheckCircle2 size={16} />}
          <span>{t.message}</span>
        </div>
      ))}
    </div>
  );
}

export function Modal({
  title,
  onClose,
  children,
  wide = false,
}: {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
  wide?: boolean;
}) {
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={cx("modal", wide && "modal-wide")} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head">
          <h2>{title}</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Close dialog">
            <X size={18} />
          </button>
        </div>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  );
}

export function useConfirm() {
  const [pending, setPending] = useState<null | { message: string; resolve: (ok: boolean) => void }>(null);
  const confirm = (message: string) =>
    new Promise<boolean>((resolve) => setPending({ message, resolve }));
  const dialog = pending ? (
    <Modal title="Please confirm" onClose={() => { pending.resolve(false); setPending(null); }}>
      <p>{pending.message}</p>
      <div className="row-actions">
        <button
          className="btn btn-danger"
          onClick={() => { pending.resolve(true); setPending(null); }}
        >
          Confirm
        </button>
        <button
          className="btn"
          onClick={() => { pending.resolve(false); setPending(null); }}
        >
          Cancel
        </button>
      </div>
    </Modal>
  ) : null;
  return { confirm, dialog };
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint ? <span className="field-hint">{hint}</span> : null}
    </label>
  );
}

export function Badge({ tone = "neutral", children }: { tone?: string; children: React.ReactNode }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

export function statusTone(status: string): string {
  switch ((status || "").toLowerCase()) {
    case "ready":
    case "completed":
    case "ok":
      return "success";
    case "failed":
    case "error":
      return "danger";
    case "processing":
    case "running":
    case "queued":
      return "warning";
    default:
      return "neutral";
  }
}

/** Minimal, XSS-safe markdown: everything is escaped first, then a small
 *  allowlisted subset (headings, bold/italic, code, links, lists) is applied. */
export function Markdown({ text }: { text: string }) {
  const html = useMemo(() => {
    const escape = (s: string) =>
      s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    const inline = (s: string) =>
      escape(s)
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
        .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>');
    const lines = (text || "").split("\n");
    const out: string[] = [];
    let inCode = false;
    let codeBuf: string[] = [];
    let inList = false;
    const closeList = () => {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
    };
    for (const line of lines) {
      if (line.trim().startsWith("```")) {
        if (inCode) {
          out.push(`<pre><code>${escape(codeBuf.join("\n"))}</code></pre>`);
          codeBuf = [];
          inCode = false;
        } else {
          closeList();
          inCode = true;
        }
        continue;
      }
      if (inCode) {
        codeBuf.push(line);
        continue;
      }
      const heading = /^(#{1,4})\s+(.*)$/.exec(line);
      if (heading) {
        closeList();
        const level = heading[1].length + 2;
        out.push(`<h${level}>${inline(heading[2].trim())}</h${level}>`);
        continue;
      }
      const item = /^\s*[-*]\s+(.*)$/.exec(line);
      if (item) {
        if (!inList) {
          out.push("<ul>");
          inList = true;
        }
        out.push(`<li>${inline(item[1])}</li>`);
        continue;
      }
      closeList();
      if (line.trim()) out.push(`<p>${inline(line)}</p>`);
    }
    if (inCode) out.push(`<pre><code>${escape(codeBuf.join("\n"))}</code></pre>`);
    closeList();
    return out.join("\n");
  }, [text]);
  return <div className="markdown" dangerouslySetInnerHTML={{ __html: html }} />;
}
