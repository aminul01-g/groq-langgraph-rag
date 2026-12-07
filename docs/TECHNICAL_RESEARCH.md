# Technical Research — Retrieval & Platform Decisions

This document records options that were investigated for RAG Studio, what was
adopted, and — equally important — what was deliberately *not* adopted (yet),
with reasons. Adoption rule used throughout: **establish a baseline,
identify a measurable weakness, select a method, evaluate reproducibly.**
Techniques are not adopted because they are popular.

## Frozen baseline (the measurement anchor)

BEIR SciFact (5,183 docs, 300 queries, external qrels, checksums in
`benchmarks/results/scifact-results.json`), `rrf_k=60` fixed a priori:

| Method | nDCG@10 | 95% CI | Recall@100 | MRR@10 |
|---|---:|---|---:|---:|
| BM25 (unstemmed) | 0.6481 | [0.603, 0.694] | 0.8659 | 0.6131 |
| Dense bge-small | 0.7215 | [0.679, 0.765] | 0.9550 | 0.6891 |
| Hybrid RRF | 0.7029 | [0.658, 0.748] | 0.9650 | 0.6736 |

Honest reading (unchanged from the original analysis): dense wins nDCG/MRR
within overlapping CIs; hybrid wins Recall@100. Fusion sensitivity, chunking
and embedder ablations, held-out splits, and NFCorpus/ArguAna checks live in
`benchmarks/results/fusion-sensitivity.md`. Any platform retrieval change is
a *new* experiment against this baseline — see `EVALUATION_METHODOLOGY.md`.

## Adopted techniques

| Technique | Why adopted | Evidence / implementation |
|---|---|---|
| Dense retrieval (exact cosine locally; pgvector/Qdrant/FAISS adapters) | Best nDCG@10 on SciFact; exact search at this scale removes ANN-recall confounds from measurement | `grounded/index.py` `DenseIndex`; platform adapters in `vectorstore.py` |
| BM25 lexical | Complementary signal (codes, names, exact terms); cheap, deterministic | `grounded/bm25.py` (unit-tested formula) |
| Hybrid + Reciprocal Rank Fusion | Best Recall@100; no score calibration needed between lexical/dense | RRF k=60 fixed from the original paper, not tuned on the test set |
| Query rewriting / multi-query | Cheap recall lever via the user's chat model; falls back to the original query on any failure | `retrieval.py` `_rewrite`, bounded counts, failures recorded in trace stages |
| Reranking | Cross-encoder is the standard precision step; LLM rerank as zero-install fallback | Capability-gated: cross-encoder only if `sentence-transformers` present, else LLM order, else recorded no-op |
| Parent-child chunking | Long documents: embed small, retrieve-precise, expand context to parent | `chunkstrategies.py` `parent_child` |
| Context compression | Sentence-level selection against query terms before assembly (deterministic, free) | `retrieval.py` `_compress` |
| Citation containment validation | Mechanical floor against unsupported sentences; fail-closed abstention | Grounded ADR-004; platform normalises bracket variants models emit (`【id】` from gpt-oss) |
| Evidence map (contradiction clusters) | Surface disagreement instead of averaging it away | Deterministic, no LLM; used by the contradiction agent |
| LangGraph agents | Multi-step tool use with explicit state, bounded loops, traced steps | `agents.py` StateGraph with deterministic-loop fallback (same tools) |

## Investigated, not (yet) adopted

| Candidate | Assessment |
|---|---|
| **HyDE** (hypothetical document embeddings) | Can help short/vague queries, but adds a generation call per query and a new failure mode (confabulated hypothetical documents polluting retrieval). No measured weakness on the frozen baseline that requires it today; revisit only with a dataset slice demonstrating the gap. |
| **Contextual retrieval** (per-chunk LLM context prefixes, Anthropic-style) | Plausible recall gains on fragmented corpora, but multiplies ingestion cost/latency and complicates chunk identity/provenance. Needs a costed A/B on a real corpus first. |
| **Self-query / structured query generation** | Useful when metadata is rich and reliable; our metadata is user-supplied and sparse, so generated filters would often be wrong. Metadata filtering exists manually instead. |
| **Adaptive / agentic retrieval** (router decides strategy per query) | The legacy prototype's LLM router was replaced by explicit, inspectable strategy config: adaptive routing hides the decision users are here to experiment with, and traces answer "why this strategy" better. The agent planner (research task) is the bounded form of this idea. |
| **Graph-enhanced retrieval** | Knowledge graph exists as an exploration/extraction feature; feeding graph neighbours into ranking is unproven on our benchmarks and risks topic drift. Revisit with relevance-labelled graph data. |
| **Learned sparse / SPLADE-style models** | Strong BEIR numbers in literature, but adds a model-serving burden; BM25+dense already covers the lexical/dense spectrum for the target document sizes. |
| **ANN indexes as default** | At thousands-to-low-millions of chunks, exact search is faster to reason about and perfectly reproducible; pgvector/Qdrant provide ANN paths when scale demands. |
| **OCR / multimodal ingestion** | Valuable for scanned corpora, but adds heavyweight, failure-prone pipelines to the default path. Parsers fail explicitly on text-less PDFs; OCR is a documented, opt-in future adapter (see report). |

## Evaluation methodology research

- **Retrieval metrics** follow standard IR practice (TREC-style Recall@K,
  Precision@K, MRR, nDCG with exponential gain) implemented in
  `grounded/metrics.py` with hand-computed unit tests and bootstrap CIs —
  small deltas on 300 queries must not be over-read.
- **Generation metrics**: token-F1/exact-match where references exist;
  faithfulness/relevancy via LLM judge are supported as *judge-labelled*
  scores (RAGAS-style concepts), never merged into measured aggregates and
  never used as the sole quality gate. The grounded SQuAD v2 study remains
  the cautionary evidence: near-perfect retrieval (R@5 0.98) coexisted with
  an extractive generator that never refused and cited correctly only 34%
  of the time — evidence sufficiency, not retrieval, was the binding
  constraint.
- **Citation correctness** is measured mechanically (containment validation
  pass rate) rather than by judge opinion where possible.

## Platform/technology choices (summary)

- **Modular monolith over microservices**: one API + worker deploys anywhere
  (SQLite locally, Postgres in Docker); domains are packages with interfaces,
  so extraction later is mechanical. Microservices would buy nothing at this scale.
- **DB-backed job queue over a broker**: ingestion/evaluation/graph jobs are
  rows with leases-by-status; the API schedules in-process and
  `rag-studio-worker` polls the same table. Zero extra infra locally; the
  `run_job_by_id` seam allows a Redis/arq/Celery swap behind the same schema.
- **pgvector default in Docker, local-exact default in dev**: one database to
  operate, tenant isolation via columns; other stores behind the adapter
  interface with honest capability flags.
- **React SPA over Streamlit for the Studio**: multi-page SaaS UX, SSE
  streaming, drag-and-drop, and typed API contracts; Streamlit remains as the
  legacy demo.
- **httpx provider adapters over vendor SDKs**: one normalised error/capability
  surface, no SDK version churn leaking into domain code; the
  OpenAI-compatible shape covers most of the market.
- **Citation bracket normalisation**: models (notably gpt-oss on Groq) emit
  `【chunkid】`; the platform layer normalises variants before the frozen
  validator parses — the frozen core itself is untouched.
