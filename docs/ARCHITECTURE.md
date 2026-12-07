# RAG Studio — System Architecture

Companion documents: `rag-studio-architecture.md` (module map, security
posture), `IMPLEMENTATION_REPORT.md` (delivery status), ADRs in `docs/adr/`
for the frozen core's foundational decisions.

## Topology

```
┌─────────────────────────────── Browser (React SPA, apps/web) ───────────────────────────────┐
│  Overview · Providers/Models · Knowledge Bases · Chat · Pipelines · Evaluation · Agents    │
│  Knowledge Graph · Traces · API/Usage/Settings   (every control calls /api/v1)               │
└───────────────────────────────────────┬───────────────────────────────────────────────────────┘
                                        │  JSON REST + SSE (chat streaming), Bearer JWT or X-API-Key
┌───────────────────────────────────────▼───────────────────────────────────────────────────────┐
│  rag_studio API (FastAPI modular monolith)                                                    │
│  auth · workspaces · providers · models · knowledge_bases · documents · ingestion ·          │
│  chunking · embeddings · vectorstore · retrieval · orchestration · pipelines ·               │
│  conversations · agents (LangGraph) · evaluations · observability · api-keys · usage · admin │
└──────┬──────────────────┬──────────────────┬──────────────────┬─────────────────┬─────────────┘
       │                  │                  │                  │                 │
  PostgreSQL          grounded core      Provider APIs       Redis-free        Filesystem
  (+pgvector opt.)    (FROZEN, reused:   (httpx adapters:    DB job queue      uploads/
  SQLite locally      BM25/RRF/citation  OpenAI-compat,      + rag-studio-     (workspace/
                      validation/metrics) Anthropic, Gemini,  worker poller     kb-scoped)
                                        Groq/Ollama/..., fastembed, mock)
```

## Request flows

**Ingestion (async):** `POST documents` → validate (size, magic-byte MIME) →
store content-addressed file → `ingestion_jobs` row (idempotency key =
doc+version+hash) → background runner (API task or worker) executes
extract → chunk (strategy) → embed (batch) → vector upsert → verify counts →
document `ready`. Failures retry ≤ `JOB_MAX_ATTEMPTS`, then `failed` with the
error on the job+document; retry endpoints re-queue. Deleting/replacing a
document purges chunks+vectors first, so deleted content is unretrievable.

**Chat / ask:** authenticate (JWT or scoped API key) → authorise workspace →
(optional rewrite/multi-query) → per-KB retrieval (dense via adapter, BM25,
hybrid RRF, metadata filters) → optional rerank → context assembly
(parent-child expansion, compression, char budget) → grounded generation
(fixed system prompt; evidence framed as data) → citation-bracket
normalisation → mechanical containment validation (frozen validator) →
supported sentences only, else abstain (strict/assisted) or flagged general
fallback (general mode) → persist conversation/message + `execution_traces`
row + usage record. Streaming emits `hits → token… → final(validated) → done`.

**Evaluation:** dataset+cases → experiment job → per case: run the same
retrieval/generation path → measured metrics (`grounded.metrics`) → optional
LLM-judged metrics (labelled) → aggregates with bootstrap CI. Frozen SciFact
baseline imports read-only into the same experiment list, source-tagged.

**Agents:** LangGraph `plan → retrieve* → synthesize → END` (bounded steps +
deadline, allowlisted tools only) or the identical deterministic loop when
LangGraph is unavailable; every step recorded on the trace.

## Boundaries & interfaces

- **Backend is the single source of business logic.** The SPA and external
  API-key clients call the same `/api/v1` routes; the frontend holds no
  retrieval/provider logic beyond presentation.
- **Provider protocol** (`providers.py`): chat/stream/embed/models/health with
  capability flags and normalised, secret-redacted errors. Domain code never
  sees vendor shapes.
- **Vector-store protocol** (`vectorstore.py`): create/upsert/delete/search/
  info, always scoped by `(workspace_id, kb_id)`; capabilities are explicit
  per adapter (approximate vs exact, filters, install requirements).
- **Frozen core seam**: platform code imports `grounded` primitives (Chunk/Hit,
  BM25Index, RRF, citation validation, metrics, evidence map, hashing/template
  mock generators) and adapts rows↔core objects at the edges. Benchmark code
  paths never pass through platform code, so historical numbers stay reproducible.

## Data architecture

29-table normalized schema (see `IMPLEMENTATION_REPORT.md` for the list),
Alembic-managed (`migrations/`, initial revision verified up/down/up).
Every tenant row carries `workspace_id`; FKs cascade within a workspace;
unique constraints encode invariants (membership, provider+model+role,
document version, pipeline version, chunk identity per version). Embeddings
live behind the vector abstraction: JSON column for the portable local
adapter, per-KB pgvector tables or Qdrant collections otherwise. Uploads are
content-addressed files under a workspace/KB-scoped directory.

## Cross-cutting concerns

- **AuthN/Z**: Argon2id passwords; 30-min JWT access + rotating httpOnly
  refresh cookies (frontend transparently refreshes on 401, with a 60s
  backend grace window for multi-tab rotation races); API keys hashed,
  scoped (read/write/admin), workspace-bound; RBAC owner/admin/member/viewer
  enforced server-side; cross-tenant reads return 404.
- **Observability**: request IDs, structured JSON logs (no question text, no
  secrets), Prometheus counters, persisted per-execution traces, usage records
  (labelled estimates unless provider-reported), audit log.
- **Reliability**: job retries with idempotency, provider fallback models,
  fail-closed grounded generation, bounded agent loops/deadlines, timeouts.
- **Security**: AES-256-GCM credential encryption (env-held key, production
  startup fails closed), upload/zip/SSRF guards, rate limiting, CORS allowlist,
  retrieved content framed as untrusted evidence (never instructions/permissions).

## Scaling notes (honest)

Single API + single worker + one Postgres is the intended deployment shape.
Known seams for growth: swap the DB job queue for arq/Celery behind
`run_job_by_id`; move rate limiting to Redis; swap `local_exact` for
pgvector/Qdrant per KB (supported today); serve the SPA from the API or a CDN
(nit: nginx config already proxies `/api`). No claim of horizontal scale is
made without those changes.
