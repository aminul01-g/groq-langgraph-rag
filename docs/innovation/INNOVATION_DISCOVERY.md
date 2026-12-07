# Innovation Discovery — Groq LangGraph RAG

Source-level baseline for the innovation mission. See `docs/innovation/IDEA_CATALOG.md`
for the ideas that build on it.

## What the repository actually is

Two generations of the same product live side by side:

1. **Legacy RAG chatbot** (`backend/`, `frontend/`) — FastAPI + LangGraph + Groq +
   Pinecone + Tavily + Streamlit. PDF ingestion, dense retrieval (k=3), an LLM router
   (`rag | web | answer | end`), a sufficiency judge, SQLite-checkpointed sessions, a
   trace viewer. Tutorial-grade, now authenticated and hardened.
2. **`grounded` flagship package** (`src/grounded/`) — local-first retrieval core:
   paragraph-aware chunking with content-addressed IDs and source offsets, BM25 +
   dense exact search fused by RRF, citation parsing with fail-closed validation,
   a FastAPI serving layer (`/ask`, `/metrics`, readiness gating, rate limiting),
   a CLI, and reproducible BEIR SciFact / SQuAD v2 benchmarks with committed results.

## Current capabilities (verified in code)

- Ingestion and retrieval: `chunking.py`, `bm25.py`, `index.py`, `embeddings.py`
  (`FastEmbedEmbedder` ONNX, `HashingEmbedder` for tests), `pipeline.py`
  (`HybridSearcher`, `GroundedPipeline`).
- Generation and validation: `generation.py` (`TemplateGenerator`,
  `OpenAICompatibleGenerator`, `parse_cited_sentences`, `validate_citations`,
  `contains_abstention`).
- Evaluation: `metrics.py` (Recall/Precision/MRR/nDCG, bootstrap CI, token F1, EM),
  `benchmarks/scifact.py`, `benchmarks/squad.py`, `benchmarks/regression.py`.
- Serving: `serving.py` (`create_app`, typed contracts, Prometheus-style metrics,
  sliding-window rate limiter, timeouts, JSON logs without question text).
- Committed evidence: SciFact BM25 0.6481 / dense 0.7215 / hybrid 0.7029 nDCG@10;
  SQuAD template baseline and a 20+20 exploratory LLM subset.

## Limitations and unfinished functionality

- `/ask` is stateless single-turn and unauthenticated; CORS defaults to `*`.
- Grounded ingestion accepts only `.md`/`.txt`; PDF ingestion lives only in the legacy app.
- `overlap_chars` is validated but not applied (documented to protect benchmark identity).
- `--rerank` is a reserved no-op; exact dense search is O(n); no ANN backend.
- Rate limiting is in-process; no index persistence in the CLI/serving path.
- Citation validation is lexical containment: a fabrication floor, not entailment.
- The legacy app still has no real-system evaluation (the eval harness exists, the
  corpus PDF is missing), and two products share one README.

## Strengths to build on

- Measurement discipline: external qrels, checksums, pre-registered protocol,
  bootstrap CIs, mock-vs-real tagging.
- Content-addressed evidence identity with offsets (ADR-002).
- Fail-closed citation validation (ADR-004).
- Clean seams: `Generator` protocol, `Embedder` protocol, searcher callable,
  `create_app` factory.

## Where innovation plugs in

- `GroundedPipeline.retrieve()` / `ask()` for retrieval-level features.
- New modules under `src/grounded/` (as `evidence.py` was added).
- `create_app()` for new typed endpoints; `cli.py` for new commands.
- `metrics.py` / `benchmarks/` for evaluation of any new capability.
- `demo_page.py` and `scripts/export_demo.py` for the user-facing demo.
