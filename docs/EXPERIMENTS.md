# Experiments — registry

Rule inherited from the frozen core: historical artifacts are never
overwritten; new experiments get new ids/configs and are compared against
the baseline. Deterministic metrics are *measured*; LLM-judge scores are
labelled and never averaged into measured results.

## Frozen historical experiments (preserved, do not overwrite)

### E-F1. BEIR SciFact retrieval benchmark
- **Setup**: 5,183 documents, 300 test queries, external qrels, embedder
  `BAAI/bge-small-en-v1.5`, one chunk per document, `rrf_k=60`.
- **Results**: BM25 nDCG@10 0.6481 [0.603, 0.694] · Dense 0.7215
  [0.679, 0.765] · Hybrid 0.7029 [0.658, 0.748]; Recall@100 hybrid 0.9650.
- **Artifacts**: `benchmarks/results/scifact-results.{json,md}`,
  `fusion-sensitivity.{json,md}` (rrf_k/candidate sweeps, chunking and
  embedder ablations, held-out splits, NFCorpus + ArguAna checks — conclusion:
  ship k=60 unchanged), `docs/benchmark-protocol.md`.
- **Reproduce** (writes new files; use `--out` elsewhere to protect history):
  `python -m grounded.cli benchmark scifact --embedder fastembed`

### E-F2. SQuAD v2 grounded-QA studies
- **Setup**: seed 7 sample, 100 answerable + 100 unanswerable.
- **Findings**: extractive baseline retrieval R@5 0.98 but 0.00 correct
  refusal and 0.3433 citation-gold accuracy; LLM subset 0.65 correct refusal
  / 0.95 citation-gold. Lesson encoded in product: evidence sufficiency and
  citation validation are measured separately from retrieval recall.
- **Artifacts**: `benchmarks/results/squad-results*.json`.

## Platform experiments (this repository, mock-harness)

### E-P1. Platform integration suite (mock provider)
- **What it measures**: harness correctness — auth/tenancy, encrypted
  providers, ingestion→chunks→cited chat, streaming, duplicate guard,
  delete-removes-retrievability, strict abstention, pipeline execution,
  API-key scopes, measured evaluation + frozen-baseline import, agent+graph,
  multi-format parsing incl. ZIP, SSRF guard, usage/audit, FAISS adapter,
  Qdrant REST contract, insights (contradictions/topics/gaps/timeline/
  brief), refresh-token rotation grace.
- **Honesty note**: mock embeddings are hashing vectors and the mock
  generator is template-based — these runs measure the *harness*, never
  semantic quality. Suite: **90 passed, 2 skipped** (2026-12-07).
- **Command**: `python -m pytest -q`

### E-P2. Live Groq verification (qualitative, not a benchmark)
- Real Groq provider connected via UI (11 models discovered), local
  fastembed embeddings, KB ingestion, cited chat/pipeline/evaluation/agent/
  graph exercised in Chromium. Bugs found live were fixed and regression-
  tested (see `BUGS_AND_FIXES.md`). No quality *scores* are claimed from
  this — it verifies integration truthfulness only.

### E-P3. Knowledge Intelligence live check (this mission)
- **Setup**: fresh KB via UI; two documents asserting conflicting trial
  results (12% vs 41% admission reduction, otherwise near-identical), one
  2020/2023 timeline document.
- **Observed**: contradiction scan reported exactly the planted pair
  (Jaccard 0.88, both chunk ids cited); topics grouped the trial chunks;
  timeline showed 2020/2023 with gap 2021–2022; after an unanswerable chat
  question, gaps listed it as unanswered and never-retrieved dropped 3/3→0/3;
  research brief (real `gpt-oss-120b`) produced a cited report with a
  disagreement section. Also caught + fixed URL-fragment false positives on
  a real résumé KB before this check (filter + Jaccard floor).
- **Status**: single-case qualitative verification; a labelled contradiction
  benchmark remains future work (gate for promoting thresholds).

### E-P5. Bounded agentic retrieval ablation (measured)

- **Question**: does a multi-round retrieval controller (plan -> retrieve ->
  sufficiency gate -> re-retrieve -> abstain) beat the shipped single-shot
  hybrid pipeline on grounded QA, and at what cost?
- **Design**: deterministic controller (`src/grounded/agentic.py`), six arms,
  one variable at a time, same corpus/generator/top_k; paired bootstrap over
  per-question metrics (2,000 resamples, seed 42). Dataset: the 55-question
  self-authored labelled set (demo/refusal set, explicitly not a headline
  retrieval benchmark).
- **Findings** (full table in `benchmarks/results/agentic-ablation.{json,md}`):
  - Arm B (lexical plan, 2 rounds for every question) is **byte-identical** to
    the shipped arm: Delta F1 0.0000, CI [0, 0]. Extra retrieval without
    information gain is pure latency.
  - Arm F (pseudo-relevance-feedback query, forced round 2) does **not** rescue
    it: coverage 0.7319 -> 0.7237, Delta F1 -0.0007 CI [-0.0021, 0.0000].
    Expansion terms are corpus-generic and pull distractors.
  - Arm D (abstain when coverage < 0.5) shifts the operating point, not quality:
    correct refusals 40.0% -> 46.7% (+0.0182, CI [0.0000, 0.0545]) while
    answered-answerable 40.0% -> 37.5% (-0.0182, CI [-0.0545, 0.0000]). Both
    intervals touch zero at n=40 answerable.
  - Coverage >= 0.5 held for 52/55 questions, so the gate exits at round 1
    almost always; term overlap is a weak sufficiency signal (mean 0.73, min 0.20).
- **Claim**: "multi-round retrieval without information gain is pure cost" and
  "a lexical coverage gate trades answered-rate for refusal-rate,
  non-significantly at this n". **Not claimed**: agentic retrieval improves
  grounded QA.
- **Next**: swap the sufficiency signal (retrieval score margin or cross-encoder
  score) and re-run the same harness — the controller isolates that variable.
- **Reproduce**: `python scripts/run_ablation.py` then
  `python scripts/render_ablation.py`.

## Not yet run (explicitly)

- Graph multi-hop vs hybrid (I-09 gate), HyDE/contextual-retrieval A/Bs
  (I-12/I-13), cross-encoder rerank study (I-15), OCR extraction accuracy
  (I-10 gate), confidence calibration (I-28). Each needs a labelled set;
  claims are withheld until the Evaluation Lab produces them.