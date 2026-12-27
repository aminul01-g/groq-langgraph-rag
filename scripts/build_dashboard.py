#!/usr/bin/env python3
"""Build a self-contained eval/trace dashboard from real run artifacts.

Reads:
  var/eval_runs/*.json   (from grounded.evaluation.evaluate_pipeline)
  var/traces/*.jsonl     (from grounded.tracing.JsonlTracer)
Writes:
  docs/EVAL_DASHBOARD.md  (tables, committed)
  var/dashboard.html      (self-contained, no external assets)

Every number comes from a file on disk; nothing is estimated. If an input is
missing the section says so instead of printing a zero.

    python scripts/build_dashboard.py
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from html import escape
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from grounded.tracing import summarize_spans  # noqa: E402

EVAL_DIRS = [REPO / "var" / "eval_runs", REPO / "eval" / "results"]
TRACE_DIR = REPO / "var" / "traces"
MD_OUT = REPO / "docs" / "EVAL_DASHBOARD.md"
HTML_OUT = REPO / "var" / "dashboard.html"


def load_runs() -> list[dict]:
    """Local runs (var/) plus committed reference runs (eval/results/), deduped by run_at."""
    runs: dict[tuple[str, str], dict] = {}
    for directory in EVAL_DIRS:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            data["_file"] = path.name
            key = (str(data.get("run_at", path.stem)), str(data.get("embedder", "")))
            runs.setdefault(key, data)
    return [runs[key] for key in sorted(runs)]


def load_spans() -> list[dict]:
    spans: list[dict] = []
    if not TRACE_DIR.is_dir():
        return spans
    for path in sorted(TRACE_DIR.glob("traces-*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    spans.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return spans


def pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def build_markdown(runs: list[dict], spans: list[dict]) -> str:
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# Evaluation dashboard",
        "",
        f"Generated `{now}` by `scripts/build_dashboard.py` from "
        f"`var/eval_runs/` ({len(runs)} run(s)) and `var/traces/` ({len(spans)} span(s)).",
        "All values are measured; missing inputs are shown as `—`.",
        "",
        "## Grounded evaluation runs",
        "",
    ]
    if not runs:
        lines += ["_No eval runs recorded yet. Run `python scripts/run_eval.py`._", ""]
    else:
        lines += [
            "| Run | Embedder | Generator | n | Answered (answerable) | Abstained (unanswerable) | Citation support | Token F1 | Latency p50 / p95 |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for run in runs:
            lines.append(
                "| `{f}` | {e} | {g} | {n} | {a} | {u} | {cs} | {f1} | {p50} / {p95} ms |".format(
                    f=run.get("_file", "?"),
                    e=run.get("embedder", "—"),
                    g=run.get("generator", "—"),
                    n=run.get("n", 0),
                    a=pct(run.get("answered_rate_answerable")),
                    u=pct(run.get("abstention_rate_unanswerable")),
                    cs=pct(run.get("citation_support_rate")),
                    f1=f"{run.get('mean_token_f1', 0):.3f}",
                    p50=run.get("latency_ms", {}).get("p50", "—"),
                    p95=run.get("latency_ms", {}).get("p95", "—"),
                )
            )
        lines.append("")

    lines += ["## Live trace spans", ""]
    if not spans:
        lines += ["_No spans recorded yet. Ask a question through the API or the MCP server._", ""]
    else:
        summary = summarize_spans(spans)
        lines += [
            f"- Spans: **{summary['n']}** ({summary['window']['from']} → {summary['window']['to']})",
            f"- Routes: {', '.join(f'`{k}`={v}' for k, v in summary['by_route'].items())}",
            f"- Services: {', '.join(f'`{k}`={v}' for k, v in summary['by_service'].items())}",
            f"- Abstain rate: **{pct(summary['abstain_rate'])}**",
            f"- Citation support rate: **{pct(summary['citation_support_rate'])}**",
            f"- Latency p50/p95/max: **{summary['latency_ms']['p50']} / "
            f"{summary['latency_ms']['p95']} / {summary['latency_ms']['max']} ms**",
            f"- Tokens: **{summary['total_tokens']}**, cost: **${summary['total_cost_usd']:.6f}**",
            "",
        ]
    return "\n".join(lines)


def _table(headers: list[str], rows: list[list[str]]) -> str:
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in row) + "</tr>" for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def build_html(runs: list[dict], spans: list[dict]) -> str:
    summary = summarize_spans(spans)
    cards = [
        ("Eval runs", str(len(runs))),
        ("Trace spans", str(summary["n"])),
        ("Abstain rate", pct(summary["abstain_rate"]) if spans else "—"),
        ("Citation support", pct(summary["citation_support_rate"]) if spans else "—"),
        ("Latency p50", f"{summary['latency_ms']['p50']} ms" if spans else "—"),
        (
            "Tokens / cost",
            f"{summary['total_tokens']} / ${summary['total_cost_usd']:.4f}" if spans else "—",
        ),
    ]
    card_html = "".join(
        f'<div class="card"><div class="k">{escape(k)}</div><div class="v">{escape(v)}</div></div>'
        for k, v in cards
    )
    run_rows = [
        [
            run.get("_file", "?"),
            run.get("embedder", "—"),
            run.get("generator", "—"),
            run.get("n", 0),
            pct(run.get("answered_rate_answerable")),
            pct(run.get("abstention_rate_unanswerable")),
            pct(run.get("citation_support_rate")),
            f"{run.get('mean_token_f1', 0):.3f}",
            f"{run.get('latency_ms', {}).get('p50', '—')} / {run.get('latency_ms', {}).get('p95', '—')}",
        ]
        for run in runs
    ]
    recent = spans[-12:]
    span_rows = [
        [
            s.get("timestamp", "")[11:19],
            s.get("operation", ""),
            s.get("route", ""),
            "yes" if s.get("abstained") else "no",
            f"{s.get('latency_ms', 0):.1f}",
            f"{s.get('citations_supported', 0)}/{s.get('citations_total', 0)}",
            (s.get("query") or "")[:60],
        ]
        for s in recent
    ]
    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>RAG Studio — evaluation dashboard</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ margin:0; padding:28px; background:#0d1117; color:#e6edf3;
         font:14px/1.5 ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,sans-serif; }}
  h1 {{ font-size:20px; margin:0 0 4px; }}
  h2 {{ font-size:14px; text-transform:uppercase; letter-spacing:.08em; color:#8b949e;
        margin:28px 0 10px; font-weight:600; }}
  .meta {{ color:#8b949e; font-size:12px; margin-bottom:20px; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; }}
  .card {{ background:#161b22; border:1px solid #21262d; border-radius:8px; padding:14px; }}
  .card .k {{ color:#8b949e; font-size:11px; text-transform:uppercase; letter-spacing:.06em; }}
  .card .v {{ font-size:22px; font-weight:600; margin-top:6px; font-variant-numeric:tabular-nums; }}
  table {{ width:100%; border-collapse:collapse; background:#161b22; border:1px solid #21262d;
           border-radius:8px; overflow:hidden; font-variant-numeric:tabular-nums; }}
  th {{ text-align:left; font-size:11px; text-transform:uppercase; letter-spacing:.05em;
        color:#8b949e; background:#1c2128; padding:8px 10px; border-bottom:1px solid #21262d; }}
  td {{ padding:8px 10px; border-bottom:1px solid #1c2128; font-size:13px; }}
  tr:last-child td {{ border-bottom:none; }}
  .empty {{ color:#8b949e; font-style:italic; }}
  footer {{ margin-top:26px; color:#8b949e; font-size:11px; }}
</style></head>
<body>
  <h1>RAG Studio — evaluation dashboard</h1>
  <div class="meta">Generated {escape(generated)} · data from <code>var/eval_runs/</code> and <code>var/traces/</code></div>
  <div class="cards">{card_html}</div>

  <h2>Grounded evaluation runs</h2>
  {_table(["Run", "Embedder", "Generator", "n", "Answered", "Abstained (unanswerable)", "Citation support", "Token F1", "p50 / p95 ms"], run_rows) if run_rows else '<p class="empty">No eval runs recorded yet — run <code>python scripts/run_eval.py</code>.</p>'}

  <h2>Recent trace spans</h2>
  {_table(["Time (UTC)", "Op", "Route", "Abstained", "ms", "Citations", "Query"], span_rows) if span_rows else '<p class="empty">No spans yet — ask a question via the API or the MCP server.</p>'}

  <footer>Numbers are measured from committed run artifacts; no estimates. Rebuild: <code>python scripts/build_dashboard.py</code></footer>
</body></html>
"""


def main() -> int:
    runs = load_runs()
    spans = load_spans()
    MD_OUT.parent.mkdir(parents=True, exist_ok=True)
    HTML_OUT.parent.mkdir(parents=True, exist_ok=True)
    MD_OUT.write_text(build_markdown(runs, spans), encoding="utf-8")
    HTML_OUT.write_text(build_html(runs, spans), encoding="utf-8")
    print(f"wrote {MD_OUT.relative_to(REPO)} ({len(runs)} runs, {len(spans)} spans)")
    print(f"wrote {HTML_OUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
