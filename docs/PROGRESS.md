# Progress Log — RAG Studio Transformation

Persistent checkpoint log. Newest entries at the bottom.

## 2026-12-07 — Phase 0 recon (before platform build)
- Inspected legacy prototype (`backend/` Groq/LangGraph/Pinecone + Streamlit) and the flagship `grounded/` core (chunking, BM25/dense/RRF, citation validation, metrics, serving, evidence map).
- Baseline tests: **69 passed, 2 skipped**. Branch `mission/transformation`; pre-existing uncommitted `evidence.py` work preserved untouched throughout.
- Frozen SciFact baseline recorded (dense nDCG@10 0.7215 etc.; checksums in `benchmarks/results/`).
- Wrote `docs/PROJECT_ASSESSMENT.md`, `docs/IMPLEMENTATION_ROADMAP.md`.

## 2026-12-07 — Stages 1–9 platform build
- Backend `src/rag_studio/` (auth/workspaces/RBAC, encrypted providers + adapters, KBs, ingestion + 8 chunkers, vector abstraction, hybrid/BM25/dense RAG with grounded validation, streaming chat, pipelines, traces, evaluation lab, LangGraph agents, knowledge graph, API keys/webhooks/usage/audit), React SPA `apps/web/`, Alembic initial migration (29 tables), Docker platform stack, CI updates.
- Commits: `2b6f9e7` backend, `fc348c4` web, `723d484` infra/docs. Docs: architecture/security/API guides + implementation report.

## 2026-12-07 — Browser review round 1 (responsive fixes, `6ed8643`)
- Inspected every screen in Chromium via screenshots: graph illegible, tables squeezing/clipping at ≤1100px, topbar wrapping, agent select truncation, internal `agent_step` traces polluting listings. Fixed all; verified visually.

## 2026-12-07 — No-workspace dead-end fix (`e41d408`)
- Reproduced on the owner's account: every page (incl. Settings) rendered the same “No workspace yet” gate, so no workspace could ever be created. Replaced with a first-run onboarding screen; verified by creating the owner's workspace live.

## 2026-12-07 — Live Groq user journey + fixes (`f4a67b4`)
- Acted as a user in Chromium with a real Groq key: provider connect/discovery (11 models), local fastembed embeddings, KB ingest, Groq chat/pipeline/eval/agent/graph all exercised.
- Bugs found & fixed live: `【chunkid】` citations rejected by validator → bracket normalisation; access-token expiry dead-end (401 storm) → transparent cookie refresh + 60s backend rotation grace; agents showing raw `INSUFFICIENT_EVIDENCE` → friendly abstention + extractive fallback; stale evaluation detail after refresh; Groq embedding capability + ASR/TTS model misclassification; citation badge colour.
- Tests after: 85 passed.

## 2026-12-07 — Master-mission completion round (current)
- Graph entity quality filter (fragment entities from headings), `kb_id` on hits/citations enabling chat source-document previews.
- Visual pipeline component editor (ordered component rows → versioned, executes server-side).
- FAISS adapter installed (`faiss-cpu`) + integration test; Qdrant REST contract test (mock transport); graph-filter unit test. Suite: **88 passed, 2 skipped**.
- Docs completed: `PRODUCT_STRATEGY.md`, `TECHNICAL_RESEARCH.md`, `ARCHITECTURE.md`, `SECURITY.md`, `EVALUATION_METHODOLOGY.md`, `DEPLOYMENT.md`, this log, `CHANGELOG.md`, `CONTRIBUTING.md`; README screenshots from the live app.
- Delivery ZIP prepared (see IMPLEMENTATION_REPORT for path/checksum).

## Remaining / next steps
- Live pgvector + Qdrant-server verification (needs a Docker daemon; compose profiles ready).
- OCR adapter for scanned PDFs (opt-in sidecar).
- Node-canvas pipeline editor (component editor shipped; canvas remains future work).
- Playwright browser E2E in CI.
- Owner: commit the pre-existing `evidence.py` changes; rotate the Groq key used in live testing.

## 2026-12-07 — Innovation mission: discovery → Knowledge Intelligence → live-user fixes
- **Project**: groq-langgraph-rag (branch mission/transformation).
- **Done**: 34 ideas catalogued (INNOVATION_DISCOVERY/IDEA_CATALOG), weighted scoring (IDEA_SELECTION_REPORT, totals computed programmatically), market/competitive research, existing-system recon docs (EXISTING_ARCHITECTURE/FEATURE_INVENTORY/TECHNICAL_DEBT), INNOVATION_ARCHITECTURE, ML_ENGINEERING_DECISIONS, EXPERIMENTS, PERFORMANCE_AND_RELIABILITY, INNOVATION_PROGRESS.
- **Built**: Knowledge Intelligence suite (`src/rag_studio/insights.py` + 5 endpoints + Insights.tsx page): KB-wide contradiction scan (frozen evidence map + substantive-claim filter + Jaccard ≥0.35 surfacing floor), topic discovery (embedding/lexical leader clustering, TF-IDF labels), knowledge gaps (abstentions/failed/thin/single-source/never-retrieved), temporal coverage+gaps, research briefs; retrieval-confidence heuristic on traces/ask responses.
- **Live verification (Chromium, 4 personas)**: résumé-KB scan exposed URL-fragment false positives → fixed + regression test + clean rescan (B-101/B-102); fresh UI KB with planted 12%-vs-41% pair detected exactly with citations; timeline gap 2021-2022; real-Groq research brief with disagreement section; gaps reflected a live abstention. Screenshot docs/screenshots/knowledge-intelligence.png.
- **Verification**: 90 passed / 2 skipped (69 baseline + 21 platform), ruff clean, frontend build OK (289.9kB/gzip 82.1kB), servers running (API :8001 pid 184050, frontend :5173).
- **Pending**: owner rotates Groq key shared earlier + commits pre-existing evidence.py changes; Docker live pgvector/Qdrant checks (no daemon here); Playwright CI; evidence-gated I-09/I-10 experiments.
- **Decisions**: surfacing policy lives in platform layer, frozen core untouched; confidence labelled heuristic (I-28 gate); experiments I-09/I-10 parked behind measured benchmarks.
- **Next**: owner key rotation; Docker stack verification; codify browser journeys as Playwright E2E.
