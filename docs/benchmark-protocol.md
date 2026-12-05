# Benchmark protocol

Version 1.0 (2026-12-04). This document fixes the measurement rules *before*
results are reported. Any change to a dataset, split, chunking rule, or metric
definition requires a version bump here and a note in the result file.

## Principles

- **External labels first.** Retrieval claims are measured on a public BEIR
  dataset with relevance judgements authored by others (SciFact). Self-authored
  question sets are used for the product demo and for refusal behaviour, and are
  labelled as such.
- **No test-set tuning.** Fusion constants (RRF k=60) and chunk sizes are fixed
  a priori from the literature, not optimised on the benchmark.
- **Every number is reproducible.** Each result file records dataset SHA-256
  checksums, the embedder, all retriever hyperparameters, and the exact CLI
  command. Mock runs are tagged and never enter a results table.
- **Uncertainty is reported.** Headline metrics carry bootstrap 95% CIs
  (2,000 resamples, seed 42). Small differences inside the interval are not
  claimed as improvements.

## Retrieval benchmark — BEIR SciFact

- Source: `https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip`
  (BEIR distribution). 5,183 documents, 300 test queries.
- Unit of retrieval: one chunk per document (`title + ". " + text`), the
  standard BEIR document-level setup, so results are comparable to published
  BEIR baselines (BM25 nDCG@10 ≈ 0.66).
- Retrievers: BM25 (k1=1.5, b=0.75, unstemmed lowercase tokens — see
  Limitations), dense (BAAI/bge-small-en-v1.5 via fastembed/ONNX, exact cosine),
  hybrid (RRF over the top 100 of each, k=60).
- Metrics: nDCG@10 (primary), Recall@100, MRR@10, plus per-query latency
  p50/p95. Queries with no judged-relevant document are excluded and counted.

## Grounded-QA benchmark — SQuAD v2 sample

- Source: official SQuAD v2.0 dev set (`dev-v2.0.json`, SHA-256 recorded in
  every result file). Fixed-seed sample (seed 7): 100 answerable + 100
  unanswerable questions. Corpus = the unique passages those questions need,
  chunked with the production chunker (189 contexts → 207 chunks at this size).
- Metrics (definitions fixed before first run):
  - **Retrieval Recall@5**: fraction of questions whose gold passage chunk is
    among the top-5 hits.
  - **Answer containment** (primary correctness metric): fraction of answered
    answerable questions where the normalised gold span occurs in the
    citation-stripped prediction. Grounded answers are sentences, not spans,
    so containment is the fair primary; token F1 and exact match are reported
    alongside (EM is expected near zero for sentence answers).
  - **Citation gold accuracy**: share of validation-supported citations whose
    chunk belongs to the gold passage.
  - **Abstention**: correct-refusal rate on unanswerable questions;
    over-refusal rate on answerable questions.
  - Latency p50/p95, tokens, cost.
- Baselines: the deterministic extractive generator (full 100+100 sample,
  reproducible offline) and an LLM generator on a labelled 20+20 subset with
  the exact model recorded. The LLM subset is exploratory (small n, free-tier
  endpoint) and is never merged into the full-sample table.
- Known finding (2026-12-05): the extractive baseline never abstains
  (0.00 correct refusal) and cites the gold passage only 34% of the time,
  despite 0.98 retrieval recall — evidence sufficiency, not retrieval, is the
  binding constraint. The LLM generator refuses 65% of unanswerable questions
  and reaches 95% citation gold accuracy on the subset.

## Limitations of the current protocol

- BM25 is unstemmed, which understates lexical baselines relative to stemmed
  implementations. Reported as a limitation, not hidden.
- SciFact measures retrieval of scientific abstracts, not product documents;
  the internal dataset covers the demo domain but is self-authored.
- Bootstrap CIs quantify sampling noise over queries only, not model variance.
