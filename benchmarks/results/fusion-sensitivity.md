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

## 5. External check: BEIR ArguAna

Same pipeline (one chunk per document, BM25 k1=1.5/b=0.75, bge-small dense,
candidates=100). 8,674 documents, 1,406 test queries, exactly 1 relevant
document per query (all qrel grades 1.0). Dataset SHA-256s are recorded in the
JSON. Index build took 5500.3 s in that environment (embed batch_size=256).

The primary contrast (rrf_k=1 vs shipped 60) was prespecified from the SciFact
held-out results before this run, as for NFCorpus.

| Method | nDCG@10 | 95% CI | Recall@100 | MRR@10 |
|---|---:|---|---:|---:|
| BM25 | 0.3290 | [0.3162, 0.3419] | 0.9381 | 0.2130 |
| Dense | 0.4303 | [0.4192, 0.4414] | 0.9886 | 0.2976 |
| rrf_k=1 | 0.4223 | [0.4116, 0.4326] | 0.9886 | 0.2861 |
| rrf_k=5 | 0.4217 | [0.4113, 0.4316] | 0.9886 | 0.2851 |
| rrf_k=10 | 0.4197 | [0.4089, 0.4301] | 0.9886 | 0.2831 |
| rrf_k=30 | 0.4138 | [0.4029, 0.4243] | 0.9886 | 0.2794 |
| **rrf_k=60 (shipped)** | **0.4109** | **[0.4000, 0.4217]** | **0.9886** | **0.2782** |
| rrf_k=500 | 0.4081 | [0.3968, 0.4190] | 0.9886 | 0.2769 |

Paired per-query deltas vs rrf_k=60 (nDCG@10): rrf1 **+0.0113, 95% CI
[0.0057, 0.0165]** (wins/ties/losses 239/953/214) — this interval excludes zero.
rrf5 (+0.0108), rrf10 (+0.0088) and rrf30 (+0.0029) intervals also exclude zero;
rrf120+ are slightly negative. These secondary rows are sensitivity only.

Two qualifications matter. First, dense-alone (0.4303) beats every hybrid
configuration on ArguAna, so fusion itself is not beneficial here at any k —
the k effect is an ordering effect within the hybrid family. Second, ArguAna
was scoped as a check with a stronger lexical system, but under this pipeline
dense still beats BM25 by a wide margin (0.4303 vs 0.3290; in-house BM25 is
unstemmed, which understates lexical baselines). A genuinely lexical-dominant
regime remains untested by these three datasets.

## 6. Interpretation

- The prespecified rrf_k=1 vs shipped 60 contrast, across three datasets:
  SciFact held-out pooled **+0.0286** (CI [0.0113, 0.0466], excludes 0);
  NFCorpus **+0.0068** (CI [-0.0023, 0.0163], includes 0);
  ArguAna **+0.0113** (CI [0.0057, 0.0165], excludes 0).
  Direction is consistent (low k ≥ shipped everywhere, monotonic decline in k
  on all three), magnitude is dataset-dependent, and one of three external
  intervals still includes zero.
- With two retrievers of unequal strength, large k dilutes the stronger system's
  top ranks; small k preserves them. How much that matters depends on the
  strength gap and relevance density, which differ across these datasets
  (relevant/query: SciFact mostly 1, NFCorpus median 16, ArguAna exactly 1
  with dense merely moderate).
- **No default change is made by this document.** Changing the shipped rrf_k
  from any single grid above would be test-set tuning. If a change is ever
  proposed, the candidate justified by this evidence chain is k=1 — selected
  on SciFact held-out folds *before* the external runs, not picked from any
  external grid maximum (NFCorpus grid max was k=5; ArguAna's was k=1) — and it
  should be proposed as a separate code change with updated headline tables.
  A lexical-dominant regime test is still missing from the evidence chain.
- The shipped value (60, the original RRF paper's constant, kept untuned) sits at
  the flat end of all three curves, which is the safe place for an untuned default.

## 7. Chunking ablation (SciFact)

One variable at a time from the shipped benchmark configuration (one chunk per
document). Variants use this repo's `chunk_document`: V1 = `ChunkingConfig`
defaults (max 1200 / min 200 / overlap 150), V2 = the README production spec
(max 1000 / overlap 200). Aggregation protocol: chunk-level top-100 hits are
collapsed to documents by first occurrence (best rank per doc); the hybrid
fuses the two aggregated doc lists at shipped rrf_k=60.

| Variant | chunks | BM25 | Dense (agg) | Hybrid60 (agg) | Hybrid Recall@100 |
|---|---:|---:|---:|---:|---:|
| V0 one-chunk/doc (shipped benchmark) | 5,183 | 0.6481 | 0.7215 | 0.7029 | 0.9650 |
| V1 repo chunker 1200/200/150 | 8,604 | 0.6272 | 0.7163 | 0.6929 | 0.9650 |
| V2 README spec 1000/200/200 | 10,030 | 0.6254 | 0.7316 | 0.6943 | 0.9583 |

95% CIs (nDCG@10): V1 dense [0.6729, 0.7586], hybrid [0.6482, 0.7373];
V2 dense [0.6890, 0.7758], hybrid [0.6477, 0.7391]; V0 CIs as in Section 1 via
the committed file. All chunked CIs overlap their V0 counterparts; no paired
significance is claimed for this slice.

Reading: chunking costs BM25 ~0.02 nDCG@10 under both variants (recall nearly
preserved at V1). Dense is roughly neutral (V1 −0.005) to slightly positive at
V2 (+0.010 nDCG, MRR 0.7023 vs 0.6891) but with lower Recall@100 (0.9383 vs
0.9550) — a trade-off, not a win. Hybrid60 sits slightly below V0 under both
chunkings (−0.010 / −0.009). Production chunking exists for citation/context
granularity in generation, a different objective than doc-level nDCG after
aggregation, so this table should not be read as a verdict on the production
path — only as evidence that chunking buys nothing on this benchmark protocol.

Source observation: `ChunkingConfig.overlap_chars` is validated in
`src/grounded/chunking.py`, but `chunk_document`'s flush logic does not
replicate trailing overlap text into the next chunk. The nominal overlap is
not currently applied; recorded here so the V1/V2 labels are not over-read.

Reproducibility: scratch harness importing this repo's modules; dense indexes
built with `DenseIndex.build` repo-default batching (V1 737 s, V2 707 s in that
environment). Values in `fusion-sensitivity.json` under
`scifact_chunking_ablation`.

## 8. Embedder ablation (SciFact)

One variable changed: the dense embedder. BM25 index, one-chunk-per-document
protocol, candidate depth (100) and hybrid config (rrf_k=60) are fixed at
shipped values. The alternative is `sentence-transformers/all-MiniLM-L6-v2`
(384-dim; the original Pinecone-path embedder) vs shipped
`BAAI/bge-small-en-v1.5`. BM25 control reproduced the committed 0.6481 exactly
in the same run.

| Dense embedder | Dense nDCG@10 | Dense Recall@100 | Dense MRR@10 | Hybrid60 nDCG@10 | Hybrid Recall@100 |
|---|---:|---:|---:|---:|---:|
| **BAAI/bge-small-en-v1.5 (shipped)** | **0.7215** | **0.9550** | **0.6891** | **0.7029** | **0.9650** |
| sentence-transformers/all-MiniLM-L6-v2 | 0.6484 | 0.9250 | 0.6068 | 0.6835 | 0.9617 |

Paired per-query deltas (MiniLM − bge-small, nDCG@10): dense **−0.0730, 95% CI
[−0.1019, −0.0449]** (wins/ties/losses 39/179/82); hybrid60 **−0.0194, CI
[−0.0380, −0.0014]** (33/219/48). Both intervals exclude zero: on SciFact the
shipped embedder is paired-significantly better, dense-alone by a wide margin
(MiniLM dense lands at BM25's level, 0.6484 vs 0.6481) and hybrid by a small
margin (BM25 fusion rescues most of the MiniLM deficit). Index builds in that
environment: MiniLM 143 s vs bge-small ~856 s under identical repo-default
batching — an environment observation, not a general speed claim.

With Section 7, both previously unablated choices named in the limitations
(chunking and embedding) now have recorded sensitivity evidence. No embedder
change is made or implied: bge-small remains the shipped default on this
evidence.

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
The ArguAna run used the same scratch harness generalized to a BEIR slug
(download, checksum, index, sweep); its index build took 5500.3 s in that
environment (8,674 documents, embed batch_size=256). Its checksums and paired
contrasts are recorded in the JSON (`arguana_external`).
