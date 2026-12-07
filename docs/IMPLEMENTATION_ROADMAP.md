# Implementation Roadmap — RAG Studio

Decisions (approved by owner, 2026-12-07): modular monolith (FastAPI +
React/Vite/TypeScript frontend replacing Streamlit for the Studio);
new package `src/rag_studio/` beside **frozen** `src/grounded/`;
PostgreSQL + pgvector as the production default with a portable local-exact
adapter for SQLite development/tests; DB-backed background job queue with a
polling worker (`rag-studio-worker`) so local dev needs no extra broker;
core workflow first, agents/knowledge-graph after the core path is green.

| Phase | Scope | Status |
|---|---|---|
| 0 | Recon: assessment, roadmap, baseline test run (69 passed, 2 skipped) | Done |
| 1 | Foundation: SQLAlchemy schema + Alembic, auth (Argon2id, JWT access + rotating refresh sessions), workspaces/RBAC/audit, Docker platform stack | Done |
| 2 | Providers: adapter registry (mock, OpenAI-compatible incl. Groq/OpenRouter/Ollama/custom/HF, Anthropic, Gemini, local fastembed), AES-GCM encrypted keys, model management, connection test/discovery, fallbacks | Done |
| 3 | Knowledge: KBs, multi-format ingestion (PDF/DOCX/TXT/MD/CSV/JSON/HTML/ZIP/URL with SSRF guard), chunking strategies incl. parent-child, vector-store abstraction (local-exact, pgvector, Qdrant REST, FAISS-optional), chunk inspector, dedup/versioning | Done |
| 4 | Advanced RAG: dense/BM25/hybrid RRF/metadata filters, query rewrite & multi-query, LLM/cross-encoder-gated reranking, context assembly/compression, grounded generation with citation validation, pipeline templates/versions/execution | Done |
| 5 | Chat & observability: conversations, SSE streaming, source panel data, persisted traces + trace viewer | Done |
| 6 | Evaluation lab: datasets/cases import, experiments, measured retrieval+generation metrics (grounded metrics), optional LLM-judged metrics clearly labelled, frozen SciFact baseline import, export/compare | Done |
| 7 | Agents (LangGraph research/summarize/compare/extract/contradiction/report with tool allowlists, step/timeout limits) + knowledge graph extraction/visualisation | Done (see report for limits) |
| 8 | Developer platform: `/api/v1` REST, API keys with scopes, webhooks (HMAC-signed, recorded deliveries), usage records, OpenAPI | Done |
| 9 | Hardening & handover: tests, Docker verification, docs, `IMPLEMENTATION_REPORT.md` | Done |

Ordering note: phases 7–8 were interleaved with 4–6 where the same seams
(retrieval components, provider adapters) made it cheaper; the core
Definition-of-Done workflow (register → workspace → provider → KB → upload →
ask with citations → inspect trace → evaluate → API access) was built and
verified before advanced modules were polished.
