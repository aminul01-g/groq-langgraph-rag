# Existing Architecture — as found before the innovation mission

This describes the repository state at mission start (branch
`mission/transformation`, base commit `60e2df8`), verified by reading source,
not README claims. The evolved architecture is in
`docs/INNOVATION_ARCHITECTURE.md` and `docs/ARCHITECTURE.md`.

## Three layers coexist

### 1. Legacy prototype (`backend/`, `frontend/`, root `docker-compose.yml`)
- Streamlit UI (`frontend/`) + FastAPI backend (`backend/`) built on
  LangChain/LangGraph with Groq for chat and Pinecone for vectors.
- Single-user, single-KB demo assumptions: API keys from env, no tenancy,
  no persistent user data model, chat-centric only.
- Status: **preserved untouched** as the legacy demo; not extended.

### 2. Flagship measured core (`src/grounded/`)
The research-grade heart of the project:
- `bm25.py` — Okapi BM25 over tokenised chunks (`grounded/text.py`).
- `index.py` — dense retrieval + Reciprocal Rank Fusion (`rrf_k=60` shipped
  after sensitivity sweeps), embedding via fastembed (`BAAI/bge-small-en-v1.5`).
- `chunks.py` — multiple chunking strategies with content-addressed ids.
- `generation.py` — system prompt constraining answers to evidence,
  `parse_cited_sentences` + `validate_citations` (lexical containment,
  supported/unsupported per sentence, fail-closed abstention).
- `metrics.py` — Recall/Precision/MRR/nDCG, bootstrap CIs; unit-tested
  against hand-computed values.
- `evidence.py` (commit `60e2df8`) — deterministic claim-level evidence map:
  sentence claims with offsets, polarity/number/year extraction, pairwise
  support/contradict/related links, clustering. No model required.
- `cli.py` — benchmark commands producing the frozen BEIR SciFact and SQuAD
  artifacts under `benchmarks/results/` (checksums recorded, regression-gated
  in CI). **Historical evidence: never overwritten by this mission.**
- `serve.py` — hardened local serving of the grounded pipeline (the process
  still occupying port 8000 during development).

### 3. RAG Studio platform (`src/rag_studio/`, `apps/web/`) — built in the
previous mission phase, this mission extends it
- FastAPI modular monolith: `routes/` (auth_workspaces, providers_models,
  knowledge, chat_pipelines, platform), services (`providers.py`,
  `retrieval.py`, `ingestion.py`, `vectorstore.py`, `chunkstrategies.py`,
  `evaluations.py`, `graph_service.py`, `agents.py`, `webhooks.py`,
  `parsers.py`, `security.py`, `insights.py` — insights added this mission).
- SQLAlchemy schema (29 tables): users/sessions, workspaces/members,
  providers/models (keys AES-256-GCM encrypted), knowledge bases, documents/
  versions/chunks, ingestion jobs (DB-backed queue + worker), conversations/
  messages, pipelines/versions/executions, execution traces, evaluation
  datasets/cases/experiments/results, entities/relationships, api keys,
  webhooks/deliveries, usage records, audit logs. Alembic initial migration
  `86a6ff8e135c`.
- React/Vite/TypeScript SPA (`apps/web/`): Overview, Providers, Knowledge
  Bases, Chat, Pipelines (+Traces), Evaluation Lab, Agents, Knowledge Graph,
  Knowledge Intelligence (this mission), API/Usage/Settings.
- Deployment: `Dockerfile.platform`, `Dockerfile.web`,
  `docker-compose.platform.yml` (Postgres+pgvector, API, worker, web nginx,
  optional Qdrant profile); legacy compose retained separately.

## Data flow (platform)

Upload → `IngestionJob` (queued) → worker parses (magic-byte-validated
parsers: PDF/DOCX/TXT/MD/CSV/JSON/HTML/ZIP/URL), chunks (8 strategies),
embeds via configured provider, stores rows + vectors via adapter
(`local_exact` default; pgvector/Qdrant/FAISS available) → chat/pipeline
retrieval (dense/BM25/hybrid RRF → optional rewrite/multi-query/rerank/
parent-child/compression) → grounded generation with citation validation →
persisted `ExecutionTrace`. Evaluation lab reuses the same engine and
`grounded.metrics`. Agents reuse retrieval + evidence map under step/time
bounds. Insights (this mission) analyse stored chunks/traces/entities
deterministically.

## Architectural constraints found

- Single-process rate limiting and in-process job execution are fine for
  single-node use; horizontal scale needs shared stores (documented seams).
- SQLite + `local_exact` is the dev default; pgvector is the Docker default
  but its live-server path could not be exercised here (no Docker daemon).
- The frozen `grounded` package is deliberately dependency-light and must
  stay stable; platform code imports it, never the reverse.
