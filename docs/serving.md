# Serving

The `grounded` package ships an HTTP service (`grounded.serving`) with typed
contracts, structured JSON logs, Prometheus-style metrics, per-IP rate
limiting, request timeouts, and readiness gating on corpus state.

## Run

```bash
pip install -e ".[serve]"
grounded-serve --corpus eval/corpus --host 127.0.0.1 --port 8000
# or: python -m grounded.serving --corpus eval/corpus
# Docker: docker build -t grounded-rag . && docker run -p 8000:8000 grounded-rag
```

Environment: `GROUNDED_CORPUS` (default corpus dir), and for
`--generator llm`: `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` (or
`OPENROUTER_API_KEY`).

## Endpoints

| Route | Description |
|---|---|
| `GET /healthz` | Liveness: always 200 while the process runs. |
| `GET /readyz` | Readiness: 200 only when the corpus index is non-empty; else 503. |
| `POST /ask` | `{"question": "..."}` → answer with per-sentence citation verdicts, hits, timings, request id. 429 when rate limited, 503 when not ready, 504 on timeout. |
| `GET /metrics` | Prometheus text: ask totals by route, abstentions, tokens, cumulative cost, latency histogram. |

## Behaviour contracts

- **Fail closed.** Empty index, provider errors, and validation failures
  produce abstentions or explicit error codes — never a fluent guess.
- **Timeouts.** `--timeout-s` bounds each ask (default 30s); expiry returns
  504 `{"error": "timeout"}`.
- **Rate limiting is single-instance.** The sliding-window limiter lives in
  process memory; multi-replica deployments must enforce limits at the
  gateway or a shared store. This limitation is deliberate and documented.
- **Log privacy.** Questions are never logged; only their length. Logs carry
  request id, route, abstention flag, and latency as JSON lines.

## Load smoke

`scripts/load_smoke.py` hammers a running instance (sequential + concurrent)
and records latency percentiles and error counts. Recorded output:
`benchmarks/results/load-smoke.txt`.
