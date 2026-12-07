# Evaluation Methodology — RAG Studio

## Principles

1. **Historical evidence is frozen.** The original BEIR SciFact results and
   SQuAD grounded-QA studies (with dataset checksums) are never overwritten;
   new experiments get new IDs and are compared against them.
2. **Measured ≠ judged.** Deterministic metrics computed from retrieved IDs
   and reference answers are *measured*. LLM-as-judge scores are labelled
   `*_llm_judged` everywhere (results, aggregates, UI badges) and never mixed
   into measured means.
3. **No number without a procedure.** Every experiment records dataset
   version, KB/pipeline/config snapshot, model configuration, and timestamp;
   results export as JSON/CSV.
4. **Uncertainty is reported.** Headline retrieval metrics carry bootstrap
   95% CIs on this codebase because small deltas on a few hundred queries are
   routinely within noise.

## Frozen baseline (historical, do not overwrite)

BEIR SciFact — 5,183 documents, 300 test queries, external qrels,
embedder `BAAI/bge-small-en-v1.5`, one chunk per document, `rrf_k=60`:

| Method | nDCG@10 | 95% CI | Recall@100 | MRR@10 |
|---|---:|---|---:|---:|
| BM25 (unstemmed) | 0.6481 | [0.603, 0.694] | 0.8659 | 0.6131 |
| Dense (bge-small) | 0.7215 | [0.679, 0.765] | 0.9550 | 0.6891 |
| Hybrid (RRF) | 0.7029 | [0.658, 0.748] | 0.9650 | 0.6736 |

Artifacts: `benchmarks/results/scifact-results.json` (checksums + latencies),
`scifact-results.md`, `fusion-sensitivity.{md,json}` (rrf_k/candidate sweeps,
chunking/embedder ablations, held-out splits, NFCorpus + ArguAna checks —
conclusion there shipped `rrf_k=60` unchanged), `squad-results*.json`,
`docs/benchmark-protocol.md`. Reproduce with
`python -m grounded.cli benchmark scifact --embedder fastembed` (writes new
files; point `--out` elsewhere to protect history — CI's regression gate does
exactly this and fails on drift beyond tolerance).

SQuAD v2 grounded-QA sample (seed 7, 100 answerable + 100 unanswerable):
retrieval R@5 0.98 for the extractive baseline, yet 0.00 correct refusal and
0.3433 citation-gold accuracy; the LLM subset reached 0.65 correct refusal
and 0.95 citation-gold accuracy. Lesson preserved in the design: retrieval
recall does not imply grounded answers — evidence sufficiency and citation
validation are measured separately.

## Platform evaluation laboratory

**Datasets**: cases carry question, optional reference answer,
`relevant_chunk_ids` (content-addressed, stable across re-ingestion) and/or
`relevant_doc_ids`. Import via bulk JSON or JSONL upload
(`{"question": …, "relevant_chunk_ids": […], "reference_answer": …}` per line).

**Measured metrics per case** (when labels exist), computed with the frozen
`grounded.metrics` implementations (unit-tested against hand-computed values):

- Retrieval: Recall@5, Precision@5, MRR@5, nDCG@5 — at chunk level when chunk
  labels exist, else document level. Definitions: standard TREC/IR;
  nDCG uses exponential gain.
- Generation: token-F1 against the reference answer, citation support rate
  (share of answer sentences passing containment validation).
- Operational: per-case latency, total tokens, estimated cost (labelled
  estimate unless the provider reported usage), plus bootstrap CI on the
  primary recall metric.

**LLM-judged metrics (optional)**: if a judge model is configured, each case
also gets `faithfulness_llm_judged` / `answer_relevancy_llm_judged` (0–1 JSON
from the judge). These are judge opinions — useful for triage, not proof;
they are excluded from measured aggregates and badged differently in the UI.

**Experiment records**: dataset id/version, KB, pipeline + config snapshot,
judge model if any, `source` (`platform` vs `frozen_benchmark`), status,
per-case results (retrieved ids+scores, answer, latency), aggregate metrics,
timestamps. Compare view aligns metric keys across 2+ experiments (including
the imported frozen baseline) without altering any of them.

## Limitations (stated plainly)

- Containment validation is lexical, not semantic entailment: faithful
  paraphrases can fail it (false abstentions), and topical-but-wrong sentences
  sharing vocabulary can pass (false accepts). It is a floor, not a proof.
- Token-F1 rewards verbosity patterns of extractive answers; treat alongside
  citation support and human inspection of traces.
- LLM judges vary by model/prompt/temperature; judge scores are not
  comparable across judge configurations.
- Small hand-made datasets (tens of cases) have wide CIs — the lab reports
  them rather than hiding them; do not claim general superiority from one
  dataset (the frozen baseline's own nDCG CIs overlap between dense/hybrid).
- Mock-provider runs (hashing embeddings / template generator) measure the
  harness, never presented as semantic-model results.
