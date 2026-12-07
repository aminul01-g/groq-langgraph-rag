# RAG Studio — Architecture & Security

## System shape

Modular monolith (one FastAPI app + one polling worker) plus a React/Vite
single-page frontend. The frozen `grounded/` package remains the measured
retrieval/evaluation core; `rag_studio/` is the product layer that reuses it
through small seams (BM25 index, RRF fusion, citation validation, metrics,
hashing/template mock generators, evidence map).

```
apps/web (React SPA) ──HTTPS/JSON + SSE──► rag_studio API (/api/v1)
                                              │  auth • workspaces • providers • KBs
                                              │  ingestion • retrieval • pipelines
                                              │  conversations • traces • evaluations
                                              │  agents • graph • api-keys • usage
                          ┌───────────────────┼───────────────────┐
                     PostgreSQL          grounded core       Provider APIs
                     (pgvector opt.)     (frozen, reused)    (https, httpx)
                          ▲
                     rag-studio-worker (polls ingestion_jobs)
```

Local development defaults to SQLite + the portable `local_exact` vector
adapter; Docker defaults to PostgreSQL. The same code paths run on both —
only the SQLAlchemy URL and the KB's vector-store adapter differ.

## Modules (`src/rag_studio/`)

| Module | Responsibility |
|---|---|
| `config.py` | Env-only settings; production fails closed without `JWT_SECRET`/`APP_ENCRYPTION_KEY` |
| `security.py` | Argon2id passwords, HS256 JWT access tokens, rotating refresh sessions (hashed), AES-256-GCM credential encryption, API-key hashing |
| `models.py` / `db.py` | Normalized schema (29 tables), every tenant row carries `workspace_id`; Alembic migrations in `migrations/` |
| `deps.py` | Principal resolution (JWT or `rsk_` API key with scopes), workspace RBAC (owner/admin/member/viewer), audit helper |
| `providers.py` | Adapter registry: mock, OpenAI-compatible family (OpenAI/Groq/OpenRouter/Ollama/HF/custom), Anthropic, Gemini, local fastembed. Capability flags are honest (e.g. Anthropic: embeddings unsupported) |
| `resolvers.py` | Model resolution (explicit → KB → workspace default), batched embeddings, usage accounting, mock seeding |
| `parsers.py` | Magic-byte format sniffing; PDF/DOCX/TXT/MD/CSV/JSON/HTML; ZIP with traversal/bomb guards; SSRF-guarded URL fetch (redirect re-validation, private-IP refusal) |
| `chunkstrategies.py` | grounded/recursive/fixed/sentence/semantic/markdown/structure/parent-child chunking with page/section/offset provenance |
| `ingestion.py` | Persisted job state machine (queued→…→ready/failed), idempotent re-runs, retries, dedup by SHA-256, document versioning, webhook events |
| `vectorstore.py` | `local_exact` (default), `pgvector` (per-KB tables), `qdrant` (REST), `faiss` (optional dep), `chroma` (explicitly unsupported with guidance) — all workspace/KB-scoped |
| `retrieval.py` | Dense/BM25/hybrid-RRF, metadata filters, query rewrite & multi-query, LLM or cross-encoder-gated reranking, parent-child expansion, context compression/assembly, grounded generation with the frozen citation validator, streaming variant, persisted traces, model fallbacks |
| `agents.py` | LangGraph StateGraph (plan→retrieve→synthesise) with allowlisted tools, step/time budgets; identical deterministic loop when LangGraph is unavailable |
| `graph_service.py` | LLM structured extraction, or a labelled offline heuristic for the mock provider; entities/relationships with chunk provenance |
| `evaluations.py` | Measured metrics via `grounded.metrics`; optional LLM-judged metrics labelled separately; frozen SciFact baseline import |
| `webhooks.py` | HMAC-signed deliveries with recorded attempts |

## Data model highlights

- Tenant isolation is structural: chunks, traces, usage and audit rows all
  carry `workspace_id`, and every query path filters on it. Cross-workspace
  access returns **404**, never 403-with-existence-leak.
- Chunk identity is the grounded content-addressed ID
  (`sha256(doc_id‖text)[:16]`) plus page/section/offsets, so citations and
  evaluation labels reference verifiable evidence after re-ingestion.
- Relational data stays relational (users, providers, jobs, traces…);
  embeddings live behind the vector-store abstraction (JSON column for the
  portable adapter, per-KB pgvector tables / Qdrant collections otherwise).

## Security controls

- Passwords: Argon2id. Sessions: 30-minute JWT access tokens + rotating,
  revocable, hashed refresh tokens (httpOnly cookie). Logout/password-reset
  revoke live sessions.
- Provider keys: AES-256-GCM encrypted at rest, never serialised by any API
  (responses carry only `api_key_set`), redacted from errors/logs.
- RBAC enforced server-side on every route; API keys carry read/write/admin
  scopes and a workspace binding.
- Uploads: size caps, magic-byte MIME sniffing (extensions untrusted), ZIP
  traversal + expansion limits, path-safe content-addressed storage.
- URL ingestion: scheme allowlist, per-redirect re-validation, DNS resolution
  checked against private/loopback/link-local/reserved ranges.
- Prompt-injection posture: retrieved text is framed as evidence data in a
  fixed system prompt; agent tools cannot be escalated by document content;
  grounded mode abstains instead of answering from unsupported text.
- Platform: CORS allowlist from env, per-IP rate limiting, request IDs,
  structured JSON logs that exclude question text and secrets, generic
  auth errors (no account enumeration on login/reset).
- Errors never return stack traces or stored secrets; provider errors are
  normalised and redacted.

## Known limits (see IMPLEMENTATION_REPORT.md for the full list)

OCR is not bundled (text-less PDFs fail ingestion explicitly). Chroma is
registered but not enabled. Cross-encoder reranking activates only if
`sentence-transformers` is installed; otherwise LLM reranking (or a recorded
no-op) is used. Password-reset tokens are issued by the API; email delivery
is the deployment's responsibility (the token is echoed only in
non-production). The DB-backed job queue is single-database simple by
design — swap `run_job_by_id` scheduling for a broker (Redis/arq/Celery)
behind the same job table when scaling beyond one API + worker pair.
