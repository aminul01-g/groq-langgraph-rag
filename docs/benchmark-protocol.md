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

## Grounded-QA benchmark — SQuAD v2 sample (next tranche)

- Fixed-seed sample (seed 7) of 200 dev questions: 100 answerable, 100
  unanswerable. Corpus = the unique passages those questions need.
- Metrics: exact match and token F1 vs the gold answer; citation precision
  (fraction of cited chunks actually supporting the sentence, judged by
  normalised quote containment); faithfulness (claim-support rate via lexical
  entailment); abstention correctness on unanswerable items; refusal rate on
  answerable items; tokens, cost, latency percentiles.

## Limitations of the current protocol

- BM25 is unstemmed, which understates lexical baselines relative to stemmed
  implementations. Reported as a limitation, not hidden.
- SciFact measures retrieval of scientific abstracts, not product documents;
  the internal dataset covers the demo domain but is self-authored.
- Bootstrap CIs quantify sampling noise over queries only, not model variance.
