# Innovation Architecture — evolved RAG Studio

Extends `EXISTING_ARCHITECTURE.md` with this mission's additions. The frozen
`grounded` core and its historical artifacts are untouched; everything new
lives in the platform layer and imports the core read-only.

## Layer view

```
┌──────────────────────────── React SPA (apps/web) ───────────────────────────┐
│ Overview · Providers · Knowledge Bases · Chat · Pipelines/Traces · Eval Lab │
│ Agents · Knowledge Graph · Knowledge Intelligence · API/Usage/Settings      │
└───────────────┬──────────────────────────────────────────────────────────────┘
                │ REST /api/v1 (+ SSE streaming chat), JWT or scoped API key
┌───────────────▼──────────────── FastAPI modular monolith ────────────────────┐
│ routes/  auth_workspaces · providers_models · knowledge · chat_pipelines     │
│          platform (evals, agents, graph, keys, webhooks, usage, insights)    │
│ services providers · resolvers · retrieval · ingestion · chunkstrategies     │
│          vectorstore · parsers · evaluations · graph_service · agents        │
│          insights (NEW) · webhooks · serializers · security · deps           │
├──────────────────────────────────────────────────────────────────────────────┤
│ DB-backed job queue + worker (ingestion, graph extraction)                   │
├──────────────────────────────────────────────────────────────────────────────┤
│ PostgreSQL+pgvector (Docker) / SQLite (local) · local_exact vector adapter   │
└──────────────────────────────────────────────────────────────────────────────┘
        │ imports (read-only)
┌───────▼─────────────── frozen grounded core ────────────────────────────────┐
│ BM25 · RRF fusion · chunking · citation validation · metrics · evidence map │
│ BEIR SciFact / SQuAD artifacts (immutable evidence)                          │
└──────────────────────────────────────────────────────────────────────────────┘
```

## This mission's additions

### Knowledge Intelligence (`src/rag_studio/insights.py`)
Deterministic analyses over stored rows — no new model dependencies:
- **Contradiction scan**: all KB chunks → frozen `build_evidence_map`
  (claims, polarity/numbers, pairwise links) → platform-side *surfacing
  policy*: substantive-claim filter (≥4 alphabetic tokens, ≥50% alpha
  ratio) removes URL/headings fragments; Jaccard ≥0.35 floor for reported
  contradictions. Caps: 400 chunks / 300 claims, `truncated` flagged.
- **Topic discovery**: greedy leader clustering over stored embeddings
  (cosine ≥0.55) with lexical-token fallback (≥0.30); TF-IDF head-term
  labels (numeric-only terms excluded); singletons reported separately.
- **Knowledge gaps**: abstained traces for the KB, failed documents,
  thin entities (≤1 relationship/document), single-source topics,
  never-retrieved chunks (trace hits vs chunk inventory).
- **Temporal coverage**: per-chunk years (metadata first, then in-text),
  per-year chunk/document counts, uncovered spans within the covered range.
- **Research brief**: reuses the bounded agent (`task_type=report`) and then
  builds a deterministic evidence map over its passages; returns sources,
  passages, contradiction links, and an explicit insufficient-evidence flag.

### Retrieval confidence (`retrieval.py`)
`_retrieval_confidence()` combines result-set fill, score spread relative
to the top hit, and supported-citation fraction; abstention scales it by
0.35. Persisted in trace params (`confidence_kind: heuristic_estimate`),
returned by ask/pipeline-execute APIs, and shown in trace detail. It is a
labelled heuristic — calibration is idea I-28, evidence-gated.

### API surface added
```
GET  /workspaces/{ws}/knowledge-bases/{kb}/insights/contradictions
GET  /workspaces/{ws}/knowledge-bases/{kb}/insights/topics
GET  /workspaces/{ws}/knowledge-bases/{kb}/insights/gaps
GET  /workspaces/{ws}/knowledge-bases/{kb}/insights/timeline
POST /workspaces/{ws}/insights/research-brief   {question, kb_ids, model_id?}
```
All resolve workspace membership server-side; cross-tenant KB ids → 404.

## Invariants preserved

1. Frozen `grounded/` + `benchmarks/results/` byte-identical evidence.
2. No insight is presented without provenance (chunk ids `[chunkid]`,
   filename/page) — the UI renders both sides of every contradiction.
3. Every visible control executes a real endpoint; analyses are read-only
   except briefs (traced agent runs, audited).
4. New code is dependency-free beyond existing extras (pure-Python maths
   over stored embeddings/tokens); FAISS/Qdrant/pgvector adapters unchanged.
5. Caps are explicit in responses (`truncated`, `chunks_considered`) rather
   than silent sampling.

## Scaling seams (unchanged, still valid)

Swap points if load demands: DB job queue → broker (job shape compatible);
in-process rate limiter → Redis/gateway; `local_exact` → pgvector/Qdrant
per-KB; single-node worker → worker pool. Insights' caps must be revisited
before multi-thousand-chunk KBs are a target (see TECHNICAL_DEBT #7).
