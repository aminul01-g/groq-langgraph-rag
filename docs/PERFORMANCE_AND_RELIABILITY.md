# Performance & Reliability — measured locally, caveats stated

All numbers below were measured on this development machine (SQLite +
`local_exact`, API on :8001) on 2026-12-07. Remote-model latencies include
network/provider time and vary; small samples are labelled with their n.
Nothing here is a scalability promise.

## Persisted trace timings (live DB, all workspaces)

From `execution_traces.timings_ms.total_ms`, grouped by kind:

| Kind | n | Mean | Median | Max |
|---|---:|---:|---:|---:|
| rag | 3 | 3184 ms | 2182 ms | 7368 ms |
| agent | 5 | 3606 ms | 458 ms | 8399 ms |
| agent_step | 7 | 1021 ms | 935 ms | 3098 ms |
| pipeline | 2 | 592 ms | 592 ms | 1181 ms |
| evaluation | 2 | 614 ms | 614 ms | 1223 ms |

Reading: single-shot RAG/pipeline calls are dominated by the remote chat
model (Groq in the live workspace); agent runs fan out to several modelled
stages (mean pulled up by multi-retrieval runs, median much lower). Mock-
provider pipeline/evaluation runs complete in well under a second locally.
These are demo-scale samples — use the Traces UI / `/metrics` on your own
deployment for representative figures.

## Knowledge Intelligence endpoint timings (local, warm)

Measured via HTTP against the running API on the small demo KB
("E2E Test KB"): contradictions 6 ms · topics 3 ms · gaps 10 ms ·
timeline 3 ms. Complexity bounds (by construction): contradiction scan is
O(chunks × claims²) capped at 400 chunks / 300 claims (≈45k pairwise
comparisons worst case); topics O(chunks × clusters) cosine, capped at 800
chunks; timeline linear, capped at 5,000 chunks. Caps are reported in each
response (`truncated`, `chunks_considered`) — never silent sampling.

## Ingestion (observed live)

Tiny text documents (≤210 B) uploaded through the UI reached `ready`
(chunked + embedded, 256-dim mock/local vectors) within ~2–6 s including
job polling. Larger files scale with parse + embedding-provider throughput;
jobs are asynchronous with progress in the UI, and idempotency keys prevent
double-ingest on retries. No large-file benchmark was run — do not extrapolate.

## Frontend / build

Production build: JS 289.9 kB (gzip 82.1 kB), CSS 12.5 kB (gzip 3.3 kB),
1589 modules — a single-page app with no code-splitting. Adequate for a
self-hosted tool; code-splitting per page is a cheap future win.

## Test-suite runtime

Full suite: **90 passed, 2 skipped in ~6 s** (mock providers, SQLite
temp DBs). CI runs the same suite plus lint/format/type gates.

## Reliability behaviours verified

- Cross-workspace access returns 404 (existence not leaked); tested for
  insights endpoints with a second tenant's KB.
- Abstention instead of hallucination when evidence is insufficient
  (live-verified in chat; measured on SQuAD in frozen studies).
- Provider failures surface as normalised 502s with redacted messages; the
  app keeps serving other workspaces.
- Ingestion failures mark the document `failed` with the error surfaced in
  Knowledge Gaps; partial states are visible, never silent.
- Refresh-token rotation grace (60 s) prevents multi-tab logout storms.

## Known performance limits / next measurements

1. pgvector/Qdrant live-server throughput unmeasured here (no Docker
   daemon) — measure at 10k/100k-chunk scale before claiming either.
2. `local_exact` loads vectors into Python per query — fine to ~10⁴–10⁵
   chunks, swap per-KB to pgvector/Qdrant beyond that.
3. Insights caps (above) bound worst-case latency at the cost of partial
   coverage on very large KBs; incremental/sampled analysis would need its
   own measured design.
4. Per-process rate limiting and in-process background jobs are
   single-node mechanisms (see ARCHITECTURE scaling seams).
