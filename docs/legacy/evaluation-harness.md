# Evaluation — groq-langgraph-rag

**Status: the harness and a real labelled dataset exist. No metrics for the
real system have been measured yet.** The real run is blocked on credentials
(Groq, Pinecone, Tavily) and a running backend — see [What is still
missing](#what-is-still-missing). Nothing in this file is a system
performance claim.

- Harness: [`eval/evaluate_rag.py`](eval/evaluate_rag.py)
- Labelled dataset: [`eval/labelled_dataset.jsonl`](eval/labelled_dataset.jsonl)
  (55 questions; the format-only sample is
  [`eval/sample_dataset.jsonl`](eval/sample_dataset.jsonl))
- Corpus: [`eval/corpus/architecture.md`](eval/corpus/architecture.md) and
  [`eval/corpus/architecture.pdf`](eval/corpus/architecture.pdf)
  (see [`eval/corpus/README.md`](eval/corpus/README.md))
- Latest harness output: [`eval/eval_results_selftest.json`](../../eval/eval_results_selftest.json)
  — mock self-test only, **not** system performance.

## The dataset

55 questions, written by hand against the corpus (the repo's own
`docs/legacy/streamlit-architecture.md` (formerly root `ARCHITECTURE.md`), copied verbatim to `eval/corpus/`).

- **40 answerable questions** — 5 per corpus section (System Architecture,
  Query Processing Flow, Document Processing Pipeline, Session State
  Management, Data Flow Diagram, Docker Container Network, Technology Stack,
  Performance Characteristics). Each entry carries `question`,
  `reference_answer` (copied or closely paraphrased from the corpus),
  `source_section` (the corpus section it comes from), and
  `"answerable": true`. Reference answers were checked mechanically: every
  answerable reference answer's content words are present in the corpus
  text, and there are no duplicate questions.
- **15 unanswerable questions** — `"answerable": false`,
  `"reference_answer": null`. Each asks for a fact that is *not* in the
  corpus but is plausible to ask about this system: the Groq model name,
  the embedding model, the Pinecone index name and region, the Tavily
  result cap, the maximum upload size, whether the API needs
  authentication, running costs, the LangGraph version, and the judge's
  sufficiency threshold — plus, since the 2026-12-01 re-grounding, the
  measured latency of any component, the measured document processing
  time per page, and how many concurrent users the system can serve.
  (Several of these answers exist in the code, not in the corpus — that
  is the point: the test is whether the system says the information is
  not in the provided documents instead of answering from general
  knowledge.) They test the router/judge/abstention behaviour,
  not retrieval.

**Re-grounded 2026-12-01:** the corpus document's Performance
Characteristics section was corrected — its latency table (~100 ms
retrieval, ~200 ms embedding, 1–3 s inference, 2–5 s web search, 2–10 s
end-to-end, ~1–5 s document processing per page, concurrent users limited
by API quotas) was removed as unmeasured estimates, and the section now
states that no latency or throughput figures have been measured. The
corpus copy (`eval/corpus/architecture.md`) was re-copied byte-identical
from the corrected `ARCHITECTURE.md` and the PDF regenerated. The five
dataset questions that had asked for those figures were moved to the
unanswerable set (reworded to ask for *measured* values — the correct
behaviour is now to refuse rather than repeat the removed estimates), and
five new answerable questions were added about the corrected section
(whether anything has been measured, what the old figures were, what
records per-request latency, whether a real run has been made, where the
protocol is documented). The dataset grew from 50 to 55 questions; the
answerable count stays 40 (5 per corpus section).

Limitations of the dataset: 55 questions over a single short document is a
smoke test, not a benchmark. All reference answers are short factual
statements, so token F1 rewards concise answers and penalises correct
answers phrased differently. The corpus is the project's own documentation,
so the questions are about the system itself — this measures retrieval and
grounding on known text, not domain knowledge.

## Protocol (real run)

1. Start from a clean knowledge base: `DELETE /clear-knowledge-base/`.
2. Upload the corpus: `POST /upload-document/` with
   `eval/corpus/architecture.pdf` (PDF only — the endpoint rejects other
   formats). Record `processed_chunks` from the response.
3. Run the harness with web search disabled, so document retrieval is
   isolated from the web:
   ```bash
   uvicorn backend.main:app --host 127.0.0.1 --port 8000   # from backend/
   python eval/evaluate_rag.py --base-url http://127.0.0.1:8000 \
     --dataset eval/labelled_dataset.jsonl --out eval_results.json
   ```
4. Record alongside the results: the Groq model in use
   (`openai/gpt-oss-120b` in `backend/agent.py`), the Pinecone index
   name/region, the `processed_chunks` count, and the git HEAD.

## Metrics (exact definitions)

The harness POSTs each question to `POST /chat/` with
`enable_web_search=false` and reads `response` and `trace_events`.

| Metric | Definition | Scope |
|---|---|---|
| Token F1 | SQuAD-style token overlap (precision/recall over lowercased `[a-z0-9]+` tokens) between the answer and `reference_answer` | Answerable questions only; unanswerable items have no reference and are excluded (their F1 is `null`, not 0) |
| Context overlap | Fraction of the answer's distinct tokens present in the trace's `retrieved_content_summary` | Answerable questions only. A lexical groundedness proxy, **not** faithfulness |
| Route distribution | Count of `rag_lookup` / `web_search` / `direct` trace nodes per question | Reported overall and per subset |
| Judge sufficiency rate | Share of answerable questions that went through `rag_lookup` whose trace `sufficiency_verdict` is `"Sufficient"` | Answerable subset only |
| Abstention-marker rate | Share of unanswerable questions whose answer contains one of the lexical abstention markers in `ABSTENTION_MARKERS` (`evaluate_rag.py`) | Unanswerable subset only. A weak heuristic: it detects the *words* of a refusal, not whether the refusal is correct |
| Latency p50 / p95 | Wall-clock time of the `/chat/` request, nearest-rank percentile over successful requests | Successful requests only; `null` if there were none |
| Errors | Requests that did not return a usable `/chat/` response (connection failure, HTTP error) | Counted separately; the run continues and failing rows are marked `"route": "error"` with the error recorded |

**What cannot be measured with this API:** chunk-level precision@k and
recall@k. Verified by reading `backend/main.py` and `backend/agent.py`:
the trace exposes only a 200-character `retrieved_content_summary` per
retrieval node — no chunk IDs, no similarity scores, no document
identifiers. The retriever itself (`rag_search_tool`) returns joined chunk
text with no metadata. Adding recall@k would require changing the backend
to emit chunk IDs/scores in the trace; that was out of scope for this work
(no backend retrieval/LLM code was modified).

## What was actually run

All runs below were done in this environment on 2026-12-01, with no API
keys present (`GROQ_API_KEY`, `PINECONE_API_KEY`, `TAVILY_API_KEY` all
absent — checked by name only, values never read).

### 1. Self-test on the new 55-question dataset (mock — NOT system performance)

```bash
python eval/evaluate_rag.py --self-test --dataset eval/labelled_dataset.jsonl --out eval/eval_results_selftest.json
```

Result: 55 questions, 0 errors, token F1 (answerable) **0.2392**, context
overlap **0.6742**, all 55 routed to `rag_lookup`, abstention-marker rate
**0.0**, judge sufficiency rate **1.0** (the mock always reports
"Sufficient"), latency p50 0.001 s / p95 0.002 s. The mock answers every
question with a canned sentence, so the low F1 only shows the harness
scoring real-length reference answers against generic text. **These numbers
describe the mock, not the RAG system, and must never be quoted as system
performance.** (Previous run on the 50-question set: F1 0.2236, overlap
0.6716 — the change comes from the five new answerable reference answers
after the 2026-12-01 re-grounding, not from any harness change.)

### 2. Self-test regression on the original 5-question sample

```bash
python eval/evaluate_rag.py --self-test --dataset eval/sample_dataset.jsonl --out /tmp/selftest_sample.json
```

Result: token F1 **0.526**, context overlap **0.4591** — identical to the
previously committed `eval_results_selftest.json` values (0.5260 / 0.4591).
The harness changes introduced no regression in the original metrics.

### 3. Dry run against the real endpoint (no backend running)

```bash
python eval/evaluate_rag.py --base-url http://127.0.0.1:8000 \
  --dataset eval/labelled_dataset.jsonl --out /tmp/dry_run.json
```

Result: **50/50 requests failed**, all with
`connection failed: [Errno 111] Connection refused`; the harness recorded
all 50 as `"route": "error"` with null metrics and exited 0. This is the
harness's error path working as designed, not a measurement.

### 4. Attempt to start the backend locally

```bash
uvicorn backend.main:app --host 127.0.0.1 --port 8000
# timeout: failed to run command 'uvicorn': No such file or directory
python -c "import main"   # from backend/
# ModuleNotFoundError: No module named 'fastapi'
```

The backend cannot run in this environment: no backend dependencies are
installed (no `fastapi`, `uvicorn`, `langchain`, `pinecone`), and no API
keys exist. By code inspection, starting it with dependencies but without
keys would also fail: `backend/config.py` returns `None` for all three keys
and `backend/vectorstore.py` calls `Pinecone(api_key=None)` at import time.
Installing the full stack (including `sentence-transformers`/torch) was not
attempted — it would still fail at the same missing-credentials point.

## Harness changes in this work

- **Bug fixed:** `token_f1` used to score a `null` reference answer
  against the literal word `"none"` (via `str(None)`), which would have
  given unanswerable questions a spurious F1. It now returns `None` for
  null references and those rows are excluded from F1 means.
- **Bug fixed:** the judge-sufficiency count initially included
  unanswerable rows; it now counts answerable `rag_lookup` questions only
  (found by the self-test: `judge_sufficient_n` was 50, now 40).
- **New:** per-subset reporting (`answerable` / `unanswerable` blocks with
  their own route distributions), abstention-marker rate, judge
  sufficiency rate, and graceful backend-error handling (a failed request
  is recorded as an `error` row and the run continues instead of crashing).
- **Not changed:** the mock self-test behaviour for the original sample
  (verified: identical F1/overlap), the retrieval code, the chunking, the
  models, and the trace format.

## What is still missing

A real-system run. To produce one, on a machine with the dependencies
installed and credentials configured:

```bash
# 1. Install backend deps and set keys (Groq, Pinecone, Tavily)
pip install -r backend/requirements.txt
export GROQ_API_KEY=... PINECONE_API_KEY=... TAVILY_API_KEY=...

# 2. Start the backend from backend/
uvicorn main:app --host 127.0.0.1 --port 8000

# 3. Clear the index and upload the corpus (in another terminal)
curl -X DELETE http://127.0.0.1:8000/clear-knowledge-base/
curl -X POST -F "file=@eval/corpus/architecture.pdf" \
  http://127.0.0.1:8000/upload-document/

# 4. Run the evaluation from the repo root
python eval/evaluate_rag.py --base-url http://127.0.0.1:8000 \
  --dataset eval/labelled_dataset.jsonl --out eval_results.json
```

Then record `eval_results.json` plus the model, index, chunk count, and git
HEAD next to it, and update the Status line at the top of this file. Until
then, the honest statement is: **no real-system metrics exist for this
project.** Do not quote the self-test numbers (F1 0.2392 / overlap 0.6742
on the new set, or 0.526 / 0.4591 on the sample) as system performance, and
do not quote latency figures for this system as measured — the figures
formerly listed in ARCHITECTURE.md (~100 ms retrieval, 1–3 s inference,
2–10 s end-to-end) were unmeasured estimates and have been removed from
the documentation.

## Limitations and threats to validity

- No faithfulness or hallucination metric — context overlap is lexical only.
- No retrieval precision/recall because the trace has no document IDs.
- The abstention-marker rate is a string match, not a judgement: a correct
  refusal phrased unusually scores 0, and an answer that merely contains
  "not mentioned" while still hallucinating scores 1.
- Token F1 punishes correct answers phrased differently from the reference.
- 55 questions over one short document is a smoke test, not a benchmark;
  results will not generalise to other documents.
- Answer quality depends on the Groq model and Pinecone index state; both
  must be recorded when real results are produced.
- Web search is disabled during evaluation to isolate document retrieval.
