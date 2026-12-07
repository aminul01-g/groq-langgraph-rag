# Existing Feature Inventory — verified against source at mission start

Legend: ✅ works · 🟡 partial · ❌ absent/broken · 🧪 demo-only

## Legacy prototype (`backend/` + Streamlit `frontend/`)
| Capability | Status | Evidence |
|---|---|---|
| Groq chat over Pinecone index | 🧪 | env-keyed, single index |
| LangGraph chat flow | 🧪 | `backend/` graph |
| Multi-user / workspaces | ❌ | no user model |
| Document management UI | ❌ | chat-only surface |

## Measured core (`src/grounded/`)
| Capability | Status | Notes |
|---|---|---|
| BM25 lexical retrieval | ✅ | `bm25.py`, unit-tested |
| Dense retrieval (fastembed BGE) | ✅ | BEIR SciFact frozen runs |
| Hybrid RRF fusion (k=60) | ✅ | sensitivity sweeps preserved |
| Citation validation (containment) | ✅ | fail-closed; SQuAD studies quantify limits |
| Abstention on insufficient evidence | ✅ | measured 0.65 correct refusal (LLM subset) |
| Evaluation metrics + bootstrap CI | ✅ | `metrics.py` |
| BEIR SciFact benchmark CLI | ✅ | artifacts + checksums frozen |
| SQuAD grounded-QA studies | ✅ | results preserved |
| Evidence map (claims/contradictions) | ✅ | `evidence.py`, deterministic |
| Chunking strategies | ✅ | multiple, content-addressed ids |

## Platform (`src/rag_studio/` + `apps/web/`)
| Capability | Status | Notes |
|---|---|---|
| Auth (Argon2id, JWT + rotating refresh cookies) | ✅ | live-verified; grace-window race fix applied |
| Workspaces + RBAC + audit | ✅ | cross-tenant 404 isolation tested |
| BYOAI providers (mock/OpenAI-compat/Anthropic/Gemini/fastembed) | ✅/🟡 | Groq live-verified; others contract-tested, not live |
| Model registry + defaults per role | ✅ | chat/embedding/judge roles |
| KBs, documents, chunk inspector, preview | ✅ | 8 chunk strategies |
| Parsers PDF/DOCX/TXT/MD/CSV/JSON/HTML/ZIP/URL | ✅ | SSRF-guarded URL fetch; scanned-PDF OCR ❌ |
| Background ingestion jobs + worker | ✅ | DB queue, idempotency, duplicate guard |
| Vector adapters local_exact/pgvector/Qdrant/FAISS | ✅/🟡 | FAISS integration-tested; Qdrant contract-tested; pgvector needs Docker daemon to live-verify |
| Hybrid/BM25/dense retrieval, rewrite, multi-query, rerank, parent-child, compression | ✅ | config per KB/pipeline/request |
| Streaming + non-streaming grounded chat | ✅ | SSE + persisted conversations |
| Pipelines: templates, versions, component editor, executions | ✅ | ordered components execute server-side |
| Traces (stages, hits, timings, tokens, cost) | ✅ | every run persisted |
| Evaluation Lab (datasets, experiments, compare, frozen import) | ✅ | measured vs `*_llm_judged` separation |
| Agents (research/summarize/compare/extract/contradiction/report) | ✅ | LangGraph when present; bounded tools |
| Knowledge graph extraction + visualisation | ✅ | provenance-bearing edges |
| API keys (scoped), webhooks (HMAC), usage, export | ✅ | keys shown once, hashed at rest |
| Docker platform stack | 🟡 | compose validates; image builds blocked (no daemon here) |
| Knowledge Intelligence (contradictions/topics/gaps/timeline/briefs) | ✅ NEW | this mission; live-verified |
| Retrieval confidence estimate | ✅ NEW | heuristic, labelled, on traces + ask responses |
| OCR / multimodal ingestion | ❌ | experimental I-10, evidence-gated |
| Graph-enhanced multi-hop retrieval | ❌ | experimental I-09, evidence-gated |

## Tests at mission start
69 passed / 2 skipped (grounded suite) → platform additions brought the
total to 90 passed / 2 skipped by mission end (`tests/test_rag_studio_platform.py`,
20 platform tests). Frontend production build (`tsc` + Vite) passes.
