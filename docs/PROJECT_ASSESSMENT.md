# Project Assessment — RAG Studio Transformation

Date: 2026-12-07. Branch: `mission/transformation`.
Baseline verified before changes: existing test suite **69 passed, 2 skipped**
(71 collected) via `.venv/bin/python -m pytest -q`.
Pre-existing uncommitted work preserved untouched throughout:
`src/grounded/evidence.py` + `tests/test_evidence.py` (line-aware sentence spans).

## What exists

Two parallel systems:

1. **Legacy prototype** (`backend/`, `frontend/streamlit_app.py`) — FastAPI +
   LangGraph (Groq router/judge, Tavily web) + Pinecone + Streamlit.
   Import-time client construction, PDF-only synchronous upload, a single
   shared `LEGACY_API_KEY` (fail-closed), 200-character trace summaries with
   no chunk IDs/scores, no users/workspaces/tenancy, unpinned requirements.
   Disposition: keep as legacy demo; rebuild concepts (router/judge) inside
   the new provider abstraction. Not deleted, not rewritten in place.

2. **Flagship core** (`src/grounded/`) — the measured asset, **frozen**:
   content-addressed paragraph chunking with source offsets (`chunking.py`),
   exact cosine dense index + BM25 + RRF (`index.py`, `bm25.py`), `Embedder`
   protocol with local ONNX `bge-small-en-v1.5` and a clearly-labelled
   hashing test embedder (`embeddings.py`), fail-closed grounded pipeline
   with sentence-level citation containment validation (`pipeline.py`,
   `generation.py`), metrics with bootstrap CIs (`metrics.py`), hardened
   serving (`serving.py`: rate limit, timeouts, request IDs, readiness,
   Prometheus metrics), deterministic evidence map (`evidence.py`).

## Frozen measured baseline (never overwritten or misquoted)

BEIR SciFact (5,183 docs, 300 queries, external qrels, checksums in
`benchmarks/results/scifact-results.json`): BM25 nDCG@10 0.6481 ·
Dense 0.7215 · Hybrid 0.7029 (Recall@100 0.9650). SQuAD v2 grounded-QA
results and fusion/chunking/embedder sensitivity analyses live in
`benchmarks/results/`. Any improved retrieval is a *new* experiment compared
against this baseline; mock/self-test numbers are never presented as system
measurements (existing `mock`/`real` tagging discipline in `eval/tracking.py`).

## Gaps the platform must fill

Users/sessions/RBAC; workspaces with tenant isolation; provider credential
encryption and model management for multiple providers; knowledge bases;
multi-format asynchronous ingestion with jobs and chunk inspection;
conversations with streaming and citations; persisted execution traces;
pipeline configuration/versioning; evaluation datasets/experiments UI;
API keys/scopes, webhooks, usage and audit logs; agents; knowledge graph;
a real web frontend; Alembic migrations; reproducible Docker stack.

## Reuse map

| Existing piece | New use |
|---|---|
| `grounded.Chunk/Hit/Trace`, chunk IDs/offsets | Platform chunk records, citations, traces |
| `grounded.BM25Index`, `reciprocal_rank_fusion`, `DenseIndex` | BM25/hybrid retrieval components; FAISS/local adapter seam |
| `grounded.validate_citations` / `parse_cited_sentences` | Grounded generation validation (unchanged rules) |
| `grounded.metrics` (Recall@K…nDCG, bootstrap CI, token-F1) | Evaluation laboratory metrics |
| `grounded.TemplateGenerator`, `HashingEmbedder` | Mock provider (explicitly labelled test/demo only) |
| `grounded.build_evidence_map` | Contradiction-detection agent workflow |
| `grounded.serving` patterns (request IDs, JSON logs, rate limit) | Platform middleware conventions |
| `eval/` labelled dataset + tracking discipline | Evaluation import + mock/real labelling |

## Technical debt carried in consciously

- Legacy `backend/`+Streamlit remain runnable but unsupported; deprecation
  note in README, removal is a separate decision after parity.
- OCR is capability-gated (no OCR engine bundled); scanned PDFs without a
  text layer fail ingestion with an explicit error instead of silent emptiness.
- Chroma adapter is registered as unsupported (no silent no-op); Qdrant is
  implemented over its REST API and exercised with mocked transport tests.
- Email delivery for password reset is token-based API architecture only
  (no SMTP provider configured); reset tokens are returned per API contract
  for the deployment to deliver.
