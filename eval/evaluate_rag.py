#!/usr/bin/env python3
"""Evaluate the LangGraph RAG service against a labelled question set.

Requires a running backend (with its own credentials) for a real run:

    python eval/evaluate_rag.py --base-url http://localhost:8000 \
        --dataset eval/sample_dataset.jsonl --out eval_results.json

Use --self-test to exercise the full harness against a local mock /chat/
endpoint. That mode needs no API keys and verifies the evaluation logic; its
numbers are NOT results for the actual RAG system.

Metrics: token F1 vs reference answers, lexical overlap with the retrieved
context summary (a groundedness proxy, not faithfulness), route distribution,
answer length, and response latency percentiles. Chunk-level precision/recall
is not available because the API trace exposes only a 200-char content summary.
"""
import argparse
import json
import re
import statistics
import threading
import time
import urllib.request
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOKEN = re.compile(r"[a-z0-9]+")


def tokens(text):
    return TOKEN.findall(str(text).lower())


def token_f1(pred, ref):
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


def chat(base_url, session_id, question, enable_web_search=False):
    payload = json.dumps({"session_id": session_id, "query": question,
                          "enable_web_search": enable_web_search}).encode()
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/", data=payload,
        headers={"Content-Type": "application/json"})
    started = time.time()
    with urllib.request.urlopen(req, timeout=120) as resp:
        body = json.load(resp)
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


def evaluate(base_url, dataset):
    rows, latencies, f1s, overlaps, routes = [], [], [], [], Counter()
    for i, item in enumerate(dataset):
        answer, events, latency = chat(base_url, f"eval-{i}", item["question"])
        route = route_of(events)
        f1 = token_f1(answer, item.get("reference_answer", ""))
        ov = overlap_ratio(answer, context_of(events))
        latencies.append(latency); f1s.append(f1); overlaps.append(ov)
        routes[route] += 1
        rows.append({"question": item["question"], "answer": answer[:300],
                     "route": route, "token_f1": round(f1, 4),
                     "context_overlap": round(ov, 4), "latency_s": round(latency, 3)})
    latencies.sort()
    return {
        "questions": len(dataset),
        "token_f1_mean": round(statistics.mean(f1s), 4),
        "context_overlap_mean": round(statistics.mean(overlaps), 4),
        "latency_p50_s": round(latencies[len(latencies) // 2], 3),
        "latency_p95_s": round(latencies[min(len(latencies) - 1,
                                             int(0.95 * len(latencies)))], 3),
        "routes": dict(routes),
        "rows": rows,
    }


class MockHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        query = json.loads(self.rfile.read(length)).get("query", "")
        answer = f"Based on the document, {query.lower()} is handled by the alpha protocol."
        body = json.dumps({"response": answer, "trace_events": [
            {"node_name": "rag_lookup", "details": {
                "retrieved_content_summary": "alpha protocol handles " + query.lower()}}]}).encode()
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
    ap.add_argument("--dataset", default="eval/sample_dataset.jsonl")
    ap.add_argument("--out", default="eval_results.json")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    dataset = [json.loads(line) for line in Path(args.dataset).read_text().splitlines() if line.strip()]
    result = self_test(dataset) if args.self_test else evaluate(args.base_url, dataset)
    Path(args.out).write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2))


if __name__ == "__main__":
    main()
