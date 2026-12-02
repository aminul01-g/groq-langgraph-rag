#!/usr/bin/env python3
"""Evaluate the LangGraph RAG service against a labelled question set.

Requires a running backend (with its own credentials) for a real run:

    python eval/evaluate_rag.py --base-url http://localhost:8000 \
        --dataset eval/labelled_dataset.jsonl --out eval_results.json

Use --self-test to exercise the full harness against a local mock /chat/
endpoint. That mode needs no API keys and verifies the evaluation logic; its
numbers are NOT results for the actual RAG system.

Dataset schema (one JSON object per line):
    {"question": str,
     "reference_answer": str | null,   # null = unanswerable from the corpus
     "source_section": str,            # corpus section, or "Not in corpus (unanswerable)"
     "answerable": bool}

Metrics: token F1 vs reference answers (answerable questions only),
lexical overlap with the retrieved context summary (a groundedness proxy,
not faithfulness), route distribution overall and per subset, the judge's
sufficiency verdict rate for answerable questions that went through
rag_lookup, an abstention-marker rate for unanswerable questions (a weak
lexical heuristic — see ABSTENTION_MARKERS), answer length, and response
latency percentiles over successful requests. Chunk-level precision/recall
is not available because the API trace exposes only a 200-char content
summary, not retrieved chunk IDs or scores.

Every run is also logged to local MLflow (see eval/tracking.py): one run
per evaluation, tagged "mock" or "real". Only runs tagged "real" count as
system measurements. Pass --no-tracking to skip logging.
"""
import argparse
import json
import re
import statistics
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    from tracking import log_eval_run
except ImportError:  # mlflow/tracking unavailable; logging is skipped, not fatal
    log_eval_run = None

TOKEN = re.compile(r"[a-z0-9]+")

# Lexical markers of an abstention ("this is not in the documents") in an
# answer. Heuristic only: it detects the *words* of a refusal, not whether
# the refusal is correct. Reported separately and never as a quality score.
ABSTENTION_MARKERS = (
    "not in the provided document",
    "not in the documents",
    "not in the provided",
    "no information",
    "does not contain",
    "do not contain",
    "don't know",
    "do not know",
    "cannot answer",
    "can't answer",
    "not mentioned",
    "not specified",
    "not available in",
    "is not covered",
    "not covered in",
    "no mention",
    "not stated in",
)


def tokens(text):
    return TOKEN.findall(str(text).lower())


def token_f1(pred, ref):
    """SQuAD-style token F1. Returns None when there is no reference answer
    (unanswerable question) so the item is excluded from F1 means instead of
    being scored against the literal word 'none'."""
    if ref is None:
        return None
    p, r = Counter(tokens(pred)), Counter(tokens(ref))
    overlap = sum((p & r).values())
    if not overlap:
        return 0.0
    precision = overlap / sum(p.values())
    recall = overlap / sum(r.values())
    return 2 * precision * recall / (precision + recall)


def overlap_ratio(pred, context):
    p, c = set(tokens(pred)), set(tokens(context))
    return len(p & c) / len(p) if p else 0.0


def abstains(answer):
    lowered = str(answer).lower()
    return any(marker in lowered for marker in ABSTENTION_MARKERS)


class BackendError(Exception):
    """The backend did not return a usable /chat/ response."""


def chat(base_url, session_id, question, enable_web_search=False):
    payload = json.dumps({"session_id": session_id, "query": question,
                          "enable_web_search": enable_web_search}).encode()
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/", data=payload,
        headers={"Content-Type": "application/json"})
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = json.load(resp)
    except urllib.error.HTTPError as e:
        raise BackendError(f"HTTP {e.code}: {e.read(200).decode(errors='replace')}")
    except urllib.error.URLError as e:
        raise BackendError(f"connection failed: {e.reason}")
    latency = time.time() - started
    return body.get("response", ""), body.get("trace_events", []), latency


def route_of(events):
    names = [e.get("node_name") for e in events]
    for name in ("rag_lookup", "web_search"):
        if name in names:
            return name
    return "direct"


def context_of(events):
    for e in events:
        if e.get("node_name") in ("rag_lookup", "web_search"):
            return (e.get("details") or {}).get("retrieved_content_summary", "")
    return ""


def sufficiency_of(events):
    """The judge's verdict from the rag_lookup trace event, if present."""
    for e in events:
        if e.get("node_name") == "rag_lookup":
            return (e.get("details") or {}).get("sufficiency_verdict")
    return None


def _percentile(sorted_values, pct):
    if not sorted_values:
        return None
    idx = min(len(sorted_values) - 1, int(pct * len(sorted_values)))
    return round(sorted_values[idx], 3)


def evaluate(base_url, dataset):
    rows, latencies, routes = [], [], Counter()
    f1s, overlaps = [], []
    errors = []
    answerable_rows, unanswerable_rows = [], []
    judge_sufficient, judge_total = 0, 0
    abstentions = 0

    for i, item in enumerate(dataset):
        answerable = item.get("answerable", item.get("reference_answer") is not None)
        try:
            answer, events, latency = chat(base_url, f"eval-{i}", item["question"])
        except BackendError as e:
            errors.append({"question": item["question"], "error": str(e)})
            rows.append({"question": item["question"], "answer": None,
                         "route": "error", "token_f1": None,
                         "context_overlap": None, "latency_s": None,
                         "error": str(e)})
            routes["error"] += 1
            (answerable_rows if answerable else unanswerable_rows).append(rows[-1])
            continue
        route = route_of(events)
        f1 = token_f1(answer, item.get("reference_answer"))
        ov = overlap_ratio(answer, context_of(events))
        verdict = sufficiency_of(events)
        if answerable and route == "rag_lookup" and verdict is not None:
            judge_total += 1
            if verdict == "Sufficient":
                judge_sufficient += 1
        if f1 is not None:
            f1s.append(f1)
            overlaps.append(ov)
        did_abstain = (not answerable) and abstains(answer)
        if did_abstain:
            abstentions += 1
        latencies.append(latency)
        routes[route] += 1
        row = {"question": item["question"], "answer": answer[:300],
               "route": route, "token_f1": round(f1, 4) if f1 is not None else None,
               "context_overlap": round(ov, 4), "latency_s": round(latency, 3),
               "answerable": answerable,
               "sufficiency_verdict": verdict}
        rows.append(row)
        (answerable_rows if answerable else unanswerable_rows).append(row)

    latencies.sort()
    n_unanswerable = len(unanswerable_rows)
    result = {
        "questions": len(dataset),
        "errors": len(errors),
        "token_f1_mean": round(statistics.mean(f1s), 4) if f1s else None,
        "context_overlap_mean": round(statistics.mean(overlaps), 4) if overlaps else None,
        "latency_p50_s": _percentile(latencies, 0.50),
        "latency_p95_s": _percentile(latencies, 0.95),
        "routes": dict(routes),
        "answerable": {
            "n": len(answerable_rows),
            "token_f1_mean": round(statistics.mean(f1s), 4) if f1s else None,
            "context_overlap_mean": round(statistics.mean(overlaps), 4) if overlaps else None,
            "routes": dict(Counter(r["route"] for r in answerable_rows)),
            # Share of answerable rag_lookup questions the judge called sufficient.
            "judge_sufficient_rate": round(judge_sufficient / judge_total, 4) if judge_total else None,
            "judge_sufficient_n": judge_total,
        },
        "unanswerable": {
            "n": n_unanswerable,
            "routes": dict(Counter(r["route"] for r in unanswerable_rows)),
            # Share whose answer contains an abstention marker (lexical
            # heuristic, not a verified correct refusal).
            "abstention_marker_rate": round(abstentions / n_unanswerable, 4) if n_unanswerable else None,
        },
        "rows": rows,
    }
    if errors:
        result["error_details"] = errors
    return result


class MockHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        query = json.loads(self.rfile.read(length)).get("query", "")
        answer = f"Based on the document, {query.lower()} is handled by the alpha protocol."
        body = json.dumps({"response": answer, "trace_events": [
            {"node_name": "rag_lookup", "details": {
                "retrieved_content_summary": "alpha protocol handles " + query.lower(),
                "sufficiency_verdict": "Sufficient"}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args, **kwargs):
        pass


def self_test(dataset):
    server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        result = evaluate(url, dataset)
        result["mode"] = "self_test_mock"
        result["warning"] = "Mock responses; NOT metrics for the actual RAG system."
        return result
    finally:
        server.shutdown()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--dataset", default="eval/labelled_dataset.jsonl")
    ap.add_argument("--out", default="eval_results.json")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--no-tracking", action="store_true",
                    help="do not log this run to MLflow")
    ap.add_argument("--tracking-uri", default=None,
                    help="MLflow tracking URI (default: <repo root>/mlruns)")
    args = ap.parse_args()
    dataset = [json.loads(line) for line in Path(args.dataset).read_text().splitlines() if line.strip()]
    result = self_test(dataset) if args.self_test else evaluate(args.base_url, dataset)
    out_path = Path(args.out)
    out_path.write_text(json.dumps(result, indent=2) + "\n")
    # Per-question results as a separate artifact, so any logged run can be
    # re-examined question by question without re-running the evaluation.
    rows_path = out_path.with_name(out_path.stem + "_rows.jsonl")
    rows_path.write_text("".join(json.dumps(r) + "\n" for r in result["rows"]))
    if not args.no_tracking and log_eval_run is not None:
        log_eval_run(result, mode="mock" if args.self_test else "real",
                     dataset_path=args.dataset, out_path=out_path,
                     rows_path=rows_path, tracking_uri=args.tracking_uri)
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2))


if __name__ == "__main__":
    main()
