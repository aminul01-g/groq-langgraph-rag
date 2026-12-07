# Implementation Report — RAG Studio Transformation

Date: 2026-12-07 · Branch: `mission/transformation`
Assessment/roadmap: `docs/PROJECT_ASSESSMENT.md`, `docs/IMPLEMENTATION_ROADMAP.md`
Architecture/security: `docs/rag-studio-architecture.md` · API: `docs/rag-studio-api.md`

## What existed initially

Two systems: (1) a legacy Groq/LangGraph/Pinecone/Streamlit prototype in
`backend/` + `frontend/` (PDF-only synchronous upload, single shared API key,
import-time provider clients, traces without chunk IDs/scores, no tenancy);
(2) the measured `grounded/` core (content-addressed chunking, exact dense +
BM25 + RRF retrieval, citation-validated fail-closed pipeline, metrics with
bootstrap CIs, hardened serving, evidence map) with 69 passing tests and a
frozen BEIR SciFact baseline (BM25 nDCG@10 0.6481, Dense 0.7215, Hybrid
0.7029; checksums in `benchmarks/results/scifact-results.json`).

Pre-existing uncommitted work found on arrival and **preserved untouched**:
`src/grounded/evidence.py` + `tests/test_evidence.py` (line-aware sentence
spans). It remains uncommitted in the working tree, exactly as found.

## What was preserved

- Entire `src/grounded/` core, benchmarks and results files: **unchanged**
  (the only diff in `grounded/` is the pre-existing user change above).
- Legacy `backend/` + Streamlit frontend: untouched, documented as legacy.
- Existing test suite: all 69 pre-existing tests still pass (2 slow skipped).
- Evaluation discipline: mock numbers are never presented as system
  measurements; the frozen SciFact baseline is importable read-only and any
  new experiment is recorded separately.

## What was redesigned / built new

- `src/rag_studio/` — modular FastAPI platform (auth, workspaces/RBAC,
  providers, KBs, ingestion, retrieval, pipelines, conversations, traces,
  evaluations, agents, graph, API keys/webhooks/usage/audit).
- `apps/web/` — React + Vite + TypeScript SPA replacing Streamlit for the
  Studio (Streamlit kept as legacy demo).
- Normalized SQLAlchemy schema (29 tables) + Alembic initial migration.
- Provider adapter layer (mock, OpenAI-compatible family incl. Groq/
  OpenRouter/Ollama/HF/custom, Anthropic, Gemini, local fastembed) with
  AES-256-GCM encrypted credentials.
- Vector-store abstraction: `local_exact` (tested default), `pgvector`,
  `qdrant` (REST), `faiss` (optional), `chroma` (explicitly unsupported).
- DB-backed background job queue + standalone polling worker
  (`rag-studio-worker`); Docker platform stack (`docker-compose.platform.yml`).

## Feature status (honest)

### Completed and verified end-to-end (mock provider, no keys needed)

Register/login/refresh/logout, password-reset token flow, workspaces with
owner/admin/member/viewer RBAC and cross-tenant 404 isolation, audit logs ·
Provider CRUD with encrypted keys (ciphertext inspected in DB; plaintext
never returned), connection test, model discovery/import, model registry
with defaults/params · Knowledge bases with chunking/vector config ·
Async ingestion (TXT/MD/CSV/JSON/HTML/ZIP verified; PDF/DOCX parsers
implemented) with dedup (409), URL ingestion + SSRF guard, document
replace-as-version, delete-removes-retrievability, chunk inspector ·
Dense/BM25/hybrid-RRF retrieval, metadata filters, query rewrite &
multi-query, parent-child expansion, context compression/assembly ·
Grounded generation reusing the frozen citation validator (strict abstention
verified on unanswerable questions) with model fallback logic · Streaming
chat (SSE hits→tokens→validated final), conversations, regeneration, export ·
Pipeline templates/versions/execution with server-side component validation ·
Persisted traces + trace viewer · Evaluation datasets (manual + JSONL
import), experiments with measured Recall/Precision/MRR/nDCG/token-F1/
citation-support/latency/tokens/cost + bootstrap CI, frozen SciFact baseline
import, compare + JSON/CSV export · LangGraph agents (research/summarize/
compare/extract/contradiction/report) with allowlisted tools and traced steps
(`langgraph_used: true` in live verification) · Knowledge-graph extraction
(labelled offline heuristic for mock; LLM path implemented) with graph UI and
source-passage drill-down · API keys with read/write/admin scopes (scope
denial verified), webhooks (HMAC-signed, recorded deliveries; test endpoint
implemented), usage dashboard (clearly labelled local estimates), workspace
export (credentials excluded) · **Knowledge Intelligence** (innovation mission):
KB-wide contradiction scan over the deterministic evidence map with chunk-cited
pairs, embedding/lexical topic discovery, knowledge-gap analysis (abstentions,
failed docs, thin entities, single-source topics, never-retrieved chunks),
temporal coverage with named gaps, and citation-grounded research briefs —
all live-verified in Chromium ·
labelled heuristic retrieval-confidence on traces and ask/pipeline responses ·
Alembic upgrade/downgrade/upgrade cycle on
SQLite · Frontend production build · CI updated (platform extras, frontend
build job, mission branch trigger).

### Partially completed / implemented but not live-verified here

- **Real provider calls**: **Groq live-verified end-to-end** (connection test,
  model discovery, streaming + non-streaming chat, agent, LLM graph
  extraction — see Live Groq verification below). OpenAI / Anthropic /
  Gemini / OpenRouter / Ollama / Hugging Face adapters are implemented to
  each vendor's HTTP shape with normalized errors and deterministic tests,
  but **not yet exercised against those live APIs** (no credentials here).
  Verify each with your own keys via *Test connection* first; rotate any key
  that was shared in plain text during testing.
- **pgvector adapter**: implemented (per-KB tables, cosine search, metadata
  filters); exercised only to the "unsupported on SQLite" guard locally.
  The compose stack provides `pgvector/pgvector:pg16`; run the KB with
  `vector_store=pgvector` there for a full check.
- **Qdrant adapter**: implemented over the REST API and contract-tested with a
  mock transport (collection/points/search payloads verified); not yet
  exercised against a live Qdrant server (compose profile provided, needs a
  Docker daemon).
- **FAISS adapter**: implemented, `faiss-cpu` now a platform-extra dependency,
  and integration-tested (ingest → dense ask with supported citations).
- **Chroma**: adapter registered as explicitly *unsupported* with guidance —
  not a silent no-op.
- **Cross-encoder reranking**: activates only if `sentence-transformers` is
  installed; otherwise the LLM reranker (implemented) or a recorded no-op runs.
- **OCR**: not bundled; text-less scanned PDFs fail ingestion with an
  explicit error (never silent empty success).
- **Password-reset email delivery**: token API implemented; delivery is the
  deployment's mail channel (token echoed only when `APP_ENV != production`).
- **Pipeline visual editor**: templates + a visual component editor (ordered
  component rows with add/remove/reorder, saved as versions, executed
  server-side) — there is no free-form drag-and-drop node canvas.
- **Worker process**: `rag-studio-worker` polling entrypoint implemented on
  the same job functions the API runs in-process (verified via API
  background tasks); the standalone process was not separately soak-tested.
- **Docker images**: `docker compose -f docker-compose.platform.yml config`
  validates, but image builds were **not** run here (no Docker daemon in
  this environment). First `up --build` on your machine is the verification.
- **Browser E2E**: frontend verified by production build; journeys verified
  at API level (below). No Playwright run was performed.

### Not implemented

Chroma backend, OCR engine, SMTP delivery, node-canvas pipeline editor,
multi-provider billing-accurate usage (providers that don't report usage are
labelled estimates), horizontal-scale broker (job queue is DB-backed by
design; seam documented for Redis/arq/Celery swap).

## Database changes

29-table normalized schema (`users`, `sessions`, `password_reset_tokens`,
`workspaces`, `workspace_members`, `providers`, `models`, `knowledge_bases`,
`documents`, `document_versions`, `ingestion_jobs`, `document_chunks`,
`conversations`, `messages`, `rag_pipelines`, `pipeline_versions`,
`pipeline_executions`, `execution_traces`, `evaluation_datasets`,
`evaluation_cases`, `evaluation_experiments`, `evaluation_results`,
`api_keys`, `usage_records`, `audit_logs`, `entities`, `relationships`,
`webhooks`, `webhook_deliveries`) with FKs, uniques, indexes and
`workspace_id` on every tenant row. Initial Alembic revision:
`migrations/versions/86a6ff8e135c_initial_rag_studio_schema.py`
(upgrade→downgrade→upgrade verified on SQLite).

## API endpoints (summary)

`/api/v1`: auth (register/login/refresh/logout/me/reset), workspaces +
members, providers (+test-connection/discover/import) & models (+set-default),
knowledge bases + documents (+url/replace/retry/preview/chunks) & ingestion
jobs, `rag/ask`, conversations (+messages/stream/regenerate/export),
pipeline templates/pipelines/versions/duplicate/execute/executions, traces,
evaluation datasets/cases/import + experiments (+baseline import/compare/
export), agents/run, knowledge-bases graph/extract + graph sources,
knowledge-bases insights (contradictions/topics/gaps/timeline) +
insights/research-brief,
api-keys, webhooks (+test/deliveries), usage, audit-logs, workspace export;
ops at `/healthz`, `/readyz`, `/metrics`. Full shapes: `/docs` (OpenAPI) and
`docs/rag-studio-api.md`.

## Test results (actual, this environment)

- Baseline before changes: **69 passed, 2 skipped**.
- Final full suite: **90 passed, 2 skipped** (69 pre-existing + 21 platform
  tests in `tests/test_rag_studio_platform.py` covering auth/reset + refresh
  rotation grace, tenant isolation, encrypted providers, ingestion+chunks+
  cited chat, streaming, duplicate guard, delete-removes-retrievability,
  strict abstention, citation-bracket normalisation, FAISS vector store,
  Qdrant REST contract, graph entity filtering, pipeline execution,
  API-key scopes, measured evaluation + frozen-baseline import, agent+graph,
  multi-format parsing incl. ZIP, SSRF guard, usage/audit, and the innovation
  mission's Knowledge Intelligence suite + retrieval confidence + cross-tenant
  insights isolation).
- Ruff: clean on `src` + `tests`; ruff format clean everywhere (the former
  `tests/test_evidence.py` nit was formatted when its change was committed).
- Mypy (strict, `src/grounded` only per repo config): **clean** — the 4
  historical `type-arg` errors on bare `dict` annotations in `evidence.py`
  `to_dict` methods were fixed (`dict[str, Any]`) after CI surfaced them on
  PR #12; annotation-only, no runtime change.
- Coverage gate (CI): grounded coverage **78.47%** (≥60% required) ✓.
- SciFact smoke (hashing embedder, 25 queries): runs green; hashing numbers
  are a harness property, **not** comparable to the frozen fastembed baseline.
- Frontend: `npm run build` ✓ (JS 289.9 kB / gzip 82.1 kB, CSS 12.5 kB).
- Alembic: upgrade/downgrade/upgrade ✓ (29 tables).
- Docker: `docker compose -f docker-compose.platform.yml config` ✓;
  legacy compose validates once `LEGACY_API_KEY` is set (by design).
  Image builds not run (no daemon here).

## Integration verification (live server, this environment)

A real Uvicorn server (fresh SQLite DB) was driven over HTTP, end-to-end:
register → create workspace (mock provider seeded) → provider health +
model discovery → create KB → upload document → ingestion job `completed`
(1 chunk, 1 vector) → chunk inspector → `rag/ask` answered with a supported
citation → streaming chat returned `hits`+`final` SSE events → traces listed
→ API-key-only ask succeeded → evaluation experiment `completed`
(recall@5_chunks = 1.0 on the 1-case smoke set; token-F1 0.4348 — a mock,
extractive-generator number on a single case, **not** a platform performance
claim) → agent run succeeded via LangGraph (3 traced steps) → usage recorded
(12 operations). Two defects were found and fixed by this verification: the
mock generator's topicality gate (now query-coverage based, so short
questions against long sentences answer correctly while irrelevant questions
still abstain) and webhook failure-event naming.

### Live Groq verification (same day, real credentials supplied by the owner)

Acting as a user in Chromium against the running stack: added a real Groq
provider through the UI (connection test: "11 models visible"; key stored
encrypted, never rendered), registered `openai/gpt-oss-120b` as default chat
model and local fastembed `bge-small-en-v1.5` for embeddings, created a KB,
uploaded a document (ingested, chunks inspected), and asked questions —
Groq answered with validated citations in chat, pipeline execution, a
completed evaluation experiment, a LangGraph agent run, and LLM knowledge
graph extraction (16 relationships). Bugs found and fixed during this live
pass (commit `f4a67b4`): `【chunkid】` citation brackets rejected by the
validator, access-token expiry dead-end (now transparent refresh + backend
rotation grace), agents surfacing the raw `INSUFFICIENT_EVIDENCE` sentinel,
stale evaluation detail card, Groq capability/model misclassification, and
citation-badge colouring. Owner advised to rotate the shared Groq key.

### Innovation-mission live verification (Knowledge Intelligence)

34 ideas catalogued/scored (`IDEA_CATALOG`, `IDEA_SELECTION_REPORT`); the
Knowledge Intelligence suite + retrieval confidence were built and driven in
Chromium as four personas: résumé-KB contradiction scan exposed URL-fragment
false positives (fixed in `insights.py`: substantive-claim filter + Jaccard
≥0.35 floor, regression-tested); a fresh UI-created KB with planted
conflicting trial documents (12% vs 41%) yielded exactly the planted pair
with chunk citations, correct topics/timeline (gap 2021–2022), a real-Groq
research brief with a disagreement section, and a gaps view that reflected a
live abstention. Full log: `docs/USER_SIMULATION_AND_UX_TESTING.md`,
`docs/BUGS_AND_FIXES.md` (B-101…B-104). Screenshot:
`docs/screenshots/knowledge-intelligence.png`.

## Known limitations / remaining work

Real-provider spot-verification with user credentials; pgvector/Qdrant live
checks via the compose stack; `pip install faiss-cpu` + adapter check;
Playwright browser E2E; OCR sidecar; SMTP reset delivery; retiring the legacy
Streamlit/backend stack after parity soak. (The former mypy `type-arg`
errors and the owner's uncommitted `evidence.py` changes are resolved —
committed and CI-verified.)

## Exact commands

```bash
# Local (SQLite, keyless mock provider seeded per workspace)
pip install -e ".[platform,dev]"
export JWT_SECRET=dev-secret
export APP_ENCRYPTION_KEY=$(python -c "from rag_studio.config import generate_encryption_key; print(generate_encryption_key())")
rag-studio                       # API http://localhost:8000 (docs /docs)
rag-studio-worker                # optional separate worker process
cd apps/web && npm install && npm run dev   # http://localhost:5173

# Docker (PostgreSQL + pgvector + worker + web)
JWT_SECRET=change-me \
APP_ENCRYPTION_KEY=$(python -c "from rag_studio.config import generate_encryption_key; print(generate_encryption_key())") \
  docker compose -f docker-compose.platform.yml up -d --build
# Web UI http://localhost:8080 · API http://localhost:8000/docs
# Optional: add --profile qdrant

# Tests / migrations
python -m pytest -q
alembic upgrade head             # uses DATABASE_URL (default SQLite)
```
