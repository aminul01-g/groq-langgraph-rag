# Fusion sensitivity — `rrf_k` and candidate depth (SciFact + NFCorpus)

**Status: shipped default unchanged.** `FusionConfig(rrf_k=60, candidates=100)` in
`src/grounded/index.py` remains the production configuration. This document records a
sensitivity analysis around that default. It is not a tuning result: the sweeps below
were run on the same test sets they describe, with one exception — the SciFact
held-out query-split validation (Section 3), which selects on training folds only.
Machine-readable values: `benchmarks/results/fusion-sensitivity.json`.

## 1. SciFact headline reproduction (exact)

Fresh environment (Python 3.12.13 venv, numpy 2.5.5, fastembed 0.9.1,
`BAAI/bge-small-en-v1.5`), repo code end-to-end. Dataset SHA-256 checksums match
`benchmarks/results/scifact-results.json` exactly. Index build 856.5 s
(committed run: 873090 ms).

| Method | nDCG@10 reproduced | committed | Δ | Recall@100 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| BM25 | 0.6481 | 0.6481 | +0.0000 | 0.8659 | 0.6131 |
| Dense | 0.7215 | 0.7215 | +0.0000 | 0.9550 | 0.6891 |
| Hybrid (rrf_k=60, candidates=100) | 0.7029 | 0.7029 | +0.0000 | 0.9650 | 0.6736 |

Bootstrap CIs also reproduce identically. The pipeline is deterministic given the
dataset bytes and embedder.

## 2. SciFact ablation (same indexes, rankings dumped once)

One variable at a time from cached top-1000 rankings, fused with this repo's
`reciprocal_rank_fusion`.

### A. `rrf_k` sweep (candidates=100)

| rrf_k | nDCG@10 | 95% CI | Recall@100 | MRR@10 |
|---:|---:|---|---:|---:|
| 1 | 0.7316 | [0.6907, 0.7731] | 0.9650 | 0.6946 |
| 5 | 0.7270 | [0.6843, 0.7677] | 0.9650 | 0.6886 |
| 10 | 0.7209 | [0.6774, 0.7635] | 0.9650 | 0.6848 |
| 30 | 0.7114 | [0.6673, 0.7547] | 0.9650 | 0.6783 |
| **60 (shipped)** | **0.7029** | **[0.6577, 0.7477]** | **0.9650** | **0.6736** |
| 120 | 0.7019 | [0.6562, 0.7468] | 0.9650 | 0.6732 |
| 240 | 0.7010 | [0.6556, 0.7454] | 0.9650 | 0.6726 |
| 500 | 0.7009 | [0.6555, 0.7456] | 0.9650 | 0.6726 |

nDCG@10 decreases monotonically in rrf_k. Recall@100 is unchanged (same fused set,
different ordering). CIs overlap heavily across the grid.

### B. Candidate-depth sweep (rrf_k=60)

| candidates | nDCG@10 | 95% CI | Recall@100 | MRR@10 |
|---:|---:|---|---:|---:|
| 10 | 0.7195 | [0.6773, 0.7618] | 0.8952 | 0.6805 |
| 20 | 0.7181 | [0.6752, 0.7594] | 0.9320 | 0.6802 |
| 50 | 0.7106 | [0.6661, 0.7533] | 0.9650 | 0.6767 |
| **100 (shipped)** | **0.7029** | **[0.6577, 0.7477]** | **0.9650** | **0.6736** |
| 500 | 0.7080 | [0.6646, 0.7516] | 0.9683 | 0.6761 |
| 1000 | 0.7080 | [0.6646, 0.7516] | 0.9683 | 0.6761 |

Shallow pools trade recall for nDCG. Beyond 500 the aggregates are genuinely
identical (verified by independent replication from the rankings dump: per-query
nDCG@10 identical for all 300 queries). All CIs overlap.

## 3. Held-out query-split validation within SciFact

Stratified by relevant-count; selection on training folds only; candidates=100.

- Canonical split (151/149 queries): both directions select rrf_k=1.
  A→B held-out: 0.7051 vs rrf_k=60 0.6677 (paired Δ +0.0374, 95% CI [0.0146, 0.0622]).
  B→A held-out: 0.7577 vs 0.7377 (Δ +0.0200, CI [-0.0051, 0.0454]).
- 5-fold CV: rrf_k=1 selected in all five folds; pooled held-out Δ vs 60 is
  +0.0286, paired bootstrap CI [0.0113, 0.0466]. Fold 3 alone favored 60
  (0.7395 vs 0.7270), so folds are not unanimous.
- Repeated split-half (50 seeds × 2 directions): selected rrf_k=1 in 86/100,
  rrf_k=5 in 14/100, rrf_k=60 in 0/100. Mean held-out prespecified
  rrf1−rrf60 delta +0.0287. Repeated splits reuse the same 300 queries —
  stability evidence, not independent-sample significance.

Within SciFact, the low-rrf_k advantage is not solely an artifact of selecting
on the full test set. That statement is dataset-bound (Section 4).

## 4. External check: BEIR NFCorpus

Same pipeline (one chunk per document, BM25 k1=1.5/b=0.75, bge-small dense,
candidates=100). 3,633 documents, 323 test queries; qrel grades {1: 11758, 2: 576},
all positive. Dataset SHA-256s are recorded in the JSON. Median relevant
documents per query is 16 (SciFact: mostly 1), so retriever balance differs.

The primary contrast — rrf_k=1 vs shipped 60 — was prespecified from the SciFact
held-out results before this run. NFCorpus was not used to select it.

| Method | nDCG@10 | 95% CI | Recall@100 | MRR@10 |
|---|---:|---|---:|---:|
| BM25 | 0.2997 | [0.2678, 0.3325] | 0.2246 | 0.5170 |
| Dense | 0.3430 | [0.3095, 0.3776] | 0.3057 | 0.5328 |
| rrf_k=1 | 0.3531 | [0.3208, 0.3876] | 0.3137 | 0.5584 |
| rrf_k=5 | 0.3564 | [0.3235, 0.3901] | 0.3137 | 0.5660 |
| rrf_k=10 | 0.3533 | [0.3202, 0.3876] | 0.3137 | 0.5625 |
| rrf_k=30 | 0.3509 | [0.3179, 0.3852] | 0.3137 | 0.5633 |
| **rrf_k=60 (shipped)** | **0.3463** | **[0.3133, 0.3812]** | **0.3137** | **0.5604** |
| rrf_k=500 | 0.3432 | [0.3100, 0.3778] | 0.3137 | 0.5577 |

Paired per-query deltas vs rrf_k=60 (nDCG@10): rrf1 **+0.0068, 95% CI
[-0.0023, +0.0163]** (wins/ties/losses 83/164/76) — the interval includes zero.
Lower-k sensitivity rows are all slightly positive (rrf5 +0.0100,
rrf10 +0.0069, rrf30 +0.0045) and higher-k rows slightly negative, but picking
the grid maximum (rrf_k=5) from this table would be tuning on NFCorpus and is
explicitly not done here.

## 5. Interpretation

- Low rrf_k (1–30) point estimates sit at or above the shipped 60 on **both**
  datasets, with monotonic decline as k grows. The effect is much larger on
  SciFact (held-out +0.0286) than NFCorpus (prespecified +0.0068, CI includes 0).
- With two retrievers of unequal strength, large k dilutes the stronger system's
  top ranks; small k preserves them. How much that matters depends on the
  strength gap and relevance density, which differ across these datasets.
- **No default change is justified by this evidence alone.** Changing the shipped
  rrf_k from this sensitivity analysis — on either dataset — would be test-set
  tuning. A defensible change needs a pre-registered selection rule validated on
  a further held-out dataset where the lexical system is stronger.
- The shipped value (60, the original RRF paper's constant, kept untuned) sits at
  the flat end of both curves, which is the safe place for an untuned default.

## Reproducibility note

Headline SciFact numbers reproduce with the CLI in the README
(`python -m grounded.cli benchmark scifact --embedder fastembed`); dataset checksums
are in `scifact-results.json`. The sweeps above were run with a scratch harness
importing this repo's `grounded` modules (BM25Index, DenseIndex,
reciprocal_rank_fusion, evaluate_rankings); SciFact index build 856.5 s in that
environment. The NFCorpus run used the same modules with embed batch_size=256
(SciFact reproduction used the repo's default batching) and took 2624.8 s to build
indexes in that environment. Ranking dumps from these runs are retained by the
author and are not committed; the JSON alongside this file contains the reported
metrics, checksums, and split-validation summaries needed to audit the tables.
