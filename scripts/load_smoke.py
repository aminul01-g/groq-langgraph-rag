#!/usr/bin/env python3
"""Load smoke test for a running grounded-serve instance.

Usage: python scripts/load_smoke.py [base_url] [sequential_n] [concurrency]

Records latency percentiles and status counts; exits nonzero if any request
5xxs. Output is meant to be pasted into benchmarks/results/load-smoke.txt.
"""

from __future__ import annotations

import statistics
import sys
import threading
import time
import urllib.error
import urllib.request

QUESTIONS = [
    "Which port does the FastAPI backend run on?",
    "Which port does the Streamlit frontend run on?",
    "How are documents indexed?",
    "What does the router do?",
    "Is there information about quantum teleportation?",
]


def _ask(base: str, question: str) -> tuple[int, float]:
    payload = ('{"question": ' + repr(question).replace("'", '"') + "}").encode()
    request = urllib.request.Request(
        f"{base}/ask", data=payload, headers={"Content-Type": "application/json"}
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            response.read()
            return response.status, (time.perf_counter() - started) * 1000.0
    except urllib.error.HTTPError as error:
        return error.code, (time.perf_counter() - started) * 1000.0


def _summarize(label: str, results: list[tuple[int, float]]) -> None:
    latencies = sorted(ms for _, ms in results)
    ok = sum(1 for status, _ in results if status == 200)
    p50 = latencies[len(latencies) // 2]
    p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))]
    print(
        f"{label}: n={len(results)} ok={ok} errors={len(results) - ok} "
        f"p50={p50:.1f}ms p95={p95:.1f}ms mean={statistics.fmean(latencies):.1f}ms"
    )


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    sequential = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    concurrency = int(sys.argv[3]) if len(sys.argv) > 3 else 5

    sequential_results = [
        _ask(base, QUESTIONS[i % len(QUESTIONS)]) for i in range(sequential)
    ]
    _summarize("sequential", sequential_results)

    concurrent_results: list[tuple[int, float]] = []
    lock = threading.Lock()

    def worker(offset: int) -> None:
        for i in range(10):
            result = _ask(base, QUESTIONS[(offset + i) % len(QUESTIONS)])
            with lock:
                concurrent_results.append(result)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(concurrency)]
    started = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    wall = time.perf_counter() - started
    _summarize(f"concurrent x{concurrency} (wall {wall:.1f}s)", concurrent_results)

    failures = sum(1 for s, _ in sequential_results + concurrent_results if s >= 500)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
