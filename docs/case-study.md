# Case study: Grounded RAG — citation-verified retrieval with measured claims

## The problem

Most RAG demos answer fluently and cannot prove grounding. The prototype this
project started from was typical: a LangGraph router over Pinecone + Groq +
Tavily, with an evaluation harness whose only numbers described a mock
endpoint, and an API trace that kept a 200-character summary of retrieved text
instead of chunk IDs — making retrieval quality literally unmeasurable
(`docs/assessment.md`).

The goal was a system whose central claim — *every presented sentence is
supported by retrievable evidence* — is mechanically enforced and externally
measured: public benchmarks with checksums, a reviewer-runnable harness, and a
live demo.

## Architecture

```
corpus ──chunk──▶ chunks (content-addressed IDs + source offsets)
                      │
        ┌─────────────┼─────────────┐
     BM25 index   dense index    (exact cosine, local ONNX embeddings)
        └─────────────┼─────────────┘
                  RRF hybrid fusion
                      ▼
              evidence (top-k chunks)
                      ▼
        generator (extractive baseline | LLM)
                      ▼
        citation validation (mechanical, fail-closed)
                      ▼
        answer with supported sentences only ── or abstain
```

Serving wraps the pipeline in a FastAPI app factory: typed `/ask` contracts,
`X-Request-Id` tracing, JSON logs (no question text), Prometheus-style
`/metrics`, per-IP rate limiting, `asyncio` timeouts, and readiness gating on
corpus state (`docs/serving.md`).

### Key decisions

- **Local-first retrieval** (ADR-001): `BAAI/bge-small-en-v1.5` via fastembed
  (ONNX) + exact cosine index. No hosted vector DB, no API key — a reviewer
  reproduces every retrieval number from a clean clone.
- **Content-addressed chunk IDs** (ADR-002): `sha256(doc_id + text)[:16]` with
  source offsets, so qrels and citations reference verifiable evidence across
  re-indexing.
- **External benchmarks** (ADR-003): BEIR SciFact for retrieval, SQuAD v2 for
  grounded QA — labels authored by others, checksums committed.
- **Mechanical citation validation** (ADR-004): a sentence is supported only
  if it cites a retrieved chunk and ≥55% of its content words occur in that
  chunk. An LLM judge is a reported metric, never the display gate.

## Evaluation

Protocol fixed before results: `docs/benchmark-protocol.md` (version 1.0;
constants from the literature, never tuned on test sets; bootstrap 95% CIs).

### Retrieval — BEIR SciFact (5,183 docs, 300 queries, external qrels)

| Method | nDCG@10 | 95% CI | Recall@100 | MRR@10 |
|---|---:|---|---:|---:|
| BM25 (unstemmed) | 0.6481 | [0.603, 0.694] | 0.8659 | 0.6131 |
| Dense (bge-small) | 0.7215 | [0.679, 0.765] | 0.9550 | 0.6891 |
| Hybrid (RRF k=60) | 0.7029 | [0.658, 0.748] | **0.9650** | 0.6736 |

Honest reading: dense leads on nDCG@10/MRR@10 with overlapping intervals; the
hybrid wins Recall@100. Unstemmed BM25 understates lexical baselines
(published BEIR ≈ 0.665).

### Grounded QA — SQuAD v2 (seed 7; 100 answerable + 100 unanswerable)

| Generator | Retrieval R@5 | Containment | Token F1 | Citation gold acc. | Correct refusal | Over-refusal |
|---|---:|---:|---:|---:|---:|---:|
| Extractive baseline (full) | 0.9800 | 0.8000 | 0.0509 | 0.3433 | 0.0000 | 0.0000 |
| LLM subset 20+20 (exploratory) | 1.0000 | 0.8947 | 0.2072 | 0.9500 | 0.6500 | 0.0500 |

The finding: retrieval of the gold passage is near-perfect (0.98), yet the
extractive baseline never refuses and cites the gold passage only 34% of the
time. **Evidence sufficiency, not retrieval, is the binding constraint** — and
the LLM's refusal path closes most of the gap. Token F1 is low by design
(sentence answers vs span golds); containment is the fair primary metric.

### A bug the harness caught

The first SQuAD run showed a nonsensical 60% over-refusal from *verbatim*
quotes. Root cause: citations placed after a period (`S1. [id1] S2.`) attached
to the next sentence during parsing. Fixed by normalising placement before
splitting, with a regression test. The tables above are from the fixed parser.

### Operations

Load smoke (local, hashing embedder + extractive generator): 80 requests,
0 errors (`benchmarks/results/load-smoke.txt`). CI runs lint, format,
`mypy --strict`, pytest with a coverage gate (77%), an offline retrieval
smoke, and a Docker build + container smoke on every push.

## Limitations

- **Lexical containment rejects true paraphrases.** It is a fabrication floor,
  not an entailment proof; embedding-based support scoring is future work and
  must beat this baseline on the gold set before adoption.
- **Extractive baseline citation accuracy (0.34)** shows word-overlap sentence
  selection favours lexically similar wrong passages despite 0.98 recall.
- **LLM numbers are a small exploratory subset** (20+20, free-tier model).
  A full-sample run needs a stable endpoint.
- **Unstemmed BM25** understates the lexical baseline.
- **Single-instance rate limiting** (in-process window); multi-replica
  deployments need gateway/Redis enforcement.
- **Exact-match ≈ 0 by construction** (sentences vs gold spans) — reported,
  not hidden.

## Future work

1. Evidence-sufficiency gate (retrieval-score threshold) tuned on a dev split,
   then measured on the test sample — the ablation the SQuAD finding motivates.
2. Cross-encoder reranking behind the same interface; ANN index (HNSW) when
   corpora outgrow exact search.
3. Calibrated LLM-judge faithfulness as a reported metric (≥200 human labels).
4. Multi-instance serving (shared rate-limit store, readiness probes).

## Reproduce everything

```bash
pip install -e ".[dev,serve]"
python -m grounded.cli benchmark scifact --embedder fastembed
python -m grounded.cli benchmark squad --embedder fastembed --generator template
python -m pytest tests -q
grounded-serve --corpus eval/corpus --port 8000
```
