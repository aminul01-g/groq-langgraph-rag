# ADR-003: External benchmarks (BEIR SciFact, SQuAD v2) over self-authored only

Status: accepted (2026-12-04)

## Context

A flagship claim ("90% retrieval accuracy") measured only on questions the
author wrote, against a corpus the author curated, is not credible to a senior
reviewer. The prototype's 55-question set is honest but self-grounded in the
repo's own `ARCHITECTURE.md`.

## Decision

- Retrieval quality: BEIR SciFact test qrels (external, graded, standard).
- Grounded QA and abstention: fixed-seed SQuAD v2 sample with unanswerable
  items (next tranche).
- The repo's own labelled set stays as the demo/refusal dataset and is reported
  under that label, never as a headline retrieval number.

## Consequences

- Numbers are comparable to published BEIR baselines (BM25 nDCG@10 ≈ 0.66).
- Dataset checksums pin the exact bytes; a reviewer can recompute everything.
- Cost: SciFact measures scientific abstracts, not product docs — stated
  plainly in the benchmark protocol's limitations.
