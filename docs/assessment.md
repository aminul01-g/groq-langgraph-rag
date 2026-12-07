# Assessment of the prototype (verified against the code)

Date: 2026-12-04. Scope: the `groq-langgraph-rag` prototype on
`flagship/grounded-rag-v1` before the rewrite. Every finding cites the file
that proves it; none are taken from README summaries.

## What is good and must be preserved

- **Honest evaluation intent.** `eval/evaluate_rag.py` already separates mock
  self-test numbers from system measurements and tags MLflow runs `mock`/`real`
  (`eval/tracking.py`). The discipline is right; the measurements are missing.
- **A labelled dataset with unanswerable questions.** `eval/labelled_dataset.jsonl`
  has 55 questions, 15 of them deliberately unanswerable to test refusal. Few
  tutorial RAG projects include a refusal slice at all.
- **Containerised skeleton.** `docker-compose.yml` with a backend health check
  exists and was exercised in docker-compose smoke tests.
- **Documented indexing pipeline.** 1,000-character chunks with 200-character
  overlap and 384-dimensional embeddings (`backend/vectorstore.py:57-58`).

## Verified weaknesses (the gap to "production-grade")

1. **No real-system metrics exist.** The README states this directly:
   "No real-system metrics exist yet." The only numbers committed
   (`eval/eval_results_selftest.json`: token F1 0.2392, context overlap 0.6742)
   describe a mock endpoint, not the system.
2. **Retrieval quality is unmeasurable from the trace.** The API exposes only a
   200-character retrieved-content summary (`backend/main.py:190`) with no chunk
   IDs or scores, so precision@k / recall@k / MRR cannot be computed. The
   prototype's own `EVALUATION.md` acknowledges this.
3. **"Overlap" is marketed-adjacent to faithfulness.** `overlap_ratio`
   (`eval/evaluate_rag.py:95`) is lexical token overlap with a truncated
   summary. It is not faithfulness, and the code comment says so — but nothing
   in the repo measures faithfulness.
4. **Import-time side effects prevent offline execution.** `backend/agent.py`
   constructs `TavilySearch` and three `ChatGroq` clients at import time and
   mutates `os.environ`. The system cannot even be imported, let alone tested,
   without live credentials to three providers.
5. **Provider lock-in and model churn.** Retrieval requires Pinecone, routing
   requires Groq, web search requires Tavily. The model already changed once
   because the provider retired it (`openai/gpt-oss-120b`, commit `c651363`),
   which breaks metric reproducibility.
6. **No CI.** There is no `.github/workflows/`. The only test file is
   `tests/test_tracking.py`, which tests the tracker in mock mode.
7. **Unpinned dependencies.** `backend/requirements.txt` has no versions, so a
   benchmark run today and next month are not comparable.
8. **No authentication, rate limiting, or structured observability** — noted in
   the README itself as a security consideration.

## Diagnosis

The prototype is a competent tutorial-grade RAG agent with unusually honest
documentation. The missing layer is not features; it is measurement and
isolation: a local-first retrieval core whose outputs (chunk IDs, scores,
latency) are externally checkable, plus an external benchmark that no one can
call self-authored. That is what the flagship rebuild provides first.

## What the rebuild therefore does

1. Local embeddings (ONNX) and an exact dense index — no hosted vector DB, no
   API key required to reproduce retrieval numbers.
2. Content-addressed chunk IDs with source offsets, so qrels and citations
   reference verifiable evidence.
3. BEIR SciFact (external qrels) for retrieval; SQuAD v2 sample for grounded
   QA with unanswerable items; bootstrap CIs on every headline metric.
4. Sentence-level citation validation against retrieved text.
5. Pinned dependencies, CI (lint/types/tests/coverage), structured traces.
