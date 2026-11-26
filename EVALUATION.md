# Evaluation harness — groq-langgraph-rag

**Status:** harness built and self-tested on 2026-11-26. No metrics for the real
system are reported because Groq, Pinecone and Tavily credentials were not
available in the evaluation environment.

Script: [`eval/evaluate_rag.py`](eval/evaluate_rag.py) · Sample labelled set: [`eval/sample_dataset.jsonl`](eval/sample_dataset.jsonl)

## What the harness measures

For each labelled question it POSTs to the real `POST /chat/` endpoint with
`enable_web_search=false`, then computes:

| Metric | Definition |
|---|---|
| Token F1 | SQuAD-style token overlap between the answer and `reference_answer` |
| Context overlap | Fraction of answer tokens present in the trace's `retrieved_content_summary` — a lexical groundedness proxy, **not** faithfulness |
| Route distribution | Count of `rag_lookup` / `web_search` / `direct` decisions from `trace_events` |
| Latency p50 / p95 | Wall-clock time of the `/chat/` request |

Chunk-level precision@k and recall@k cannot be computed: the API trace exposes
only a 200-character content summary, not retrieved chunk IDs.

## Run against the real service

With credentials configured in the backend environment:

```bash
uvicorn backend.main:app --host 127.0.0.1 --port 8000   # from repo root
python eval/evaluate_rag.py --base-url http://127.0.0.1:8000 \
  --dataset eval/sample_dataset.jsonl --out eval_results.json
```

Replace the sample set with labelled questions grounded in a document you have
uploaded through `/upload-document/`; the sample file is a format example only.

## Self-test (no credentials required)

```bash
python eval/evaluate_rag.py --self-test --out eval_results_selftest.json
```

This starts a local mock `/chat/` endpoint and exercises the full evaluation
path. Measured self-test output: 5 questions, token F1 0.5260, context overlap
0.4591, all routed to `rag_lookup`. **These are mock-response numbers and must
never be presented as performance of the RAG system.**

## Limitations and threats to validity

- No faithfulness or hallucination metric — context overlap is lexical only.
- No retrieval precision/recall because the trace has no document IDs.
- The sample dataset is synthetic and not grounded in an uploaded document.
- Answer quality depends on the tied Groq model and Pinecone index state; both
  must be recorded when real results are produced.
- Web search is disabled during evaluation to isolate document retrieval.
