# Changelog

All notable changes to RAG Studio are recorded here. The frozen `grounded/`
core's own history lives in git log and `docs/adr/`.

## [Unreleased]

### Added
- RAG Studio platform: provider-agnostic FastAPI backend (`src/rag_studio/`)
  with auth/workspaces/RBAC, encrypted BYOAI provider credentials (mock,
  OpenAI-compatible family, Anthropic, Gemini, local fastembed), knowledge
  bases, multi-format background ingestion (PDF/DOCX/TXT/MD/CSV/JSON/HTML/
  ZIP/URL), 8 chunking strategies, vector-store abstraction (local-exact,
  pgvector, Qdrant REST, FAISS), hybrid BM25+dense RRF retrieval with grounded
  citation validation, streaming chat with source inspection, pipeline
  templates/versions with a visual component editor, persisted traces,
  evaluation laboratory with frozen SciFact baseline import, LangGraph agents,
  knowledge graph, API keys/scopes, signed webhooks, usage + audit logs.
- React/Vite/TypeScript frontend (`apps/web/`) covering every backend domain.
- Alembic initial migration (29 tables); Docker platform stack
  (`docker-compose.platform.yml`: Postgres/pgvector, API, worker, web, optional
  Qdrant profile); CI platform + frontend jobs.

### Fixed (from live browser use)
- No-workspace dead-end loop → first-run onboarding screen.
- Groq `【chunkid】` citations rejected by the validator → bracket normalisation.
- Access-token expiry dead-end → transparent refresh-token flow (+ backend
  rotation grace window for multi-tab races).
- Agents displaying raw `INSUFFICIENT_EVIDENCE` → friendly abstention /
  extractive fallback; evaluation detail refreshing; citation badge colours;
  Groq embedding-capability and ASR/TTS model misclassification.
- Responsive layout issues found in Chromium review (graph legibility,
  table squeezing, topbar wrap, truncated selects).

## Earlier (legacy prototype + flagship core)
- Legacy Groq/LangGraph/Pinecone/Streamlit chatbot (`backend/`, `frontend/`).
- Flagship `grounded/` measured retrieval core with BEIR SciFact + SQuAD
  benchmarks, evidence map, hardened serving, and regression-gated CI.
  See `docs/assessment.md` and git history for that phase.
