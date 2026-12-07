# ML Engineering Decisions

Each decision: problem → options considered → choice → evidence → limits.
Historical numbers are from the frozen artifacts; nothing here re-measures
them. Platform-level observations are labelled as such.

## D1. Retrieval core: BM25 + dense + RRF hybrid
- **Problem**: lexical precision vs semantic recall on scientific abstracts.
- **Options**: BM25 only, dense only, hybrid RRF (k sweep), learned fusion.
- **Choice**: hybrid RRF `rrf_k=60` shipped as platform default; dense/BM25
  selectable per KB/pipeline.
- **Evidence** (frozen BEIR SciFact, 5,183 docs / 300 queries): dense
  nDCG@10 **0.7215** [0.679, 0.765], hybrid **0.7029** [0.658, 0.748],
  BM25 **0.6481**. Recall@100: hybrid 0.9650 highest. CIs overlap —
  documented, not spun. Sensitivity sweeps (k, candidates, chunking,
  embedder, held-out splits, NFCorpus/ArguAna) shipped k=60 unchanged.
- **Limits**: one embedder family measured deeply; bge-small chosen for
  reproducibility/locality, not maximal score.

## D2. Citation validation: lexical containment, fail-closed
- **Problem**: generated sentences must be supported by retrieved chunks.
- **Options**: LLM-judge entailment; lexical containment; extractive-only.
- **Choice**: lexical containment validation (frozen core) with
  supported/unsupported per sentence; unsupported dropped in grounded mode,
  abstention when nothing survives.
- **Evidence** (frozen SQuAD studies): extractive baseline retrieval R@5
  0.98 yet 0.00 correct refusal; LLM subset 0.65 correct refusal / 0.95
  citation-gold — retrieval recall ≠ grounded answering.
- **Limits**: containment is lexical, not semantic entailment — faithful
  paraphrases can fail (false abstains), topical wrong sentences can pass.
  Stated in UI/docs; calibration study is I-28.

## D3. Contradiction detection: deterministic claim map, platform surfacing policy
- **Problem**: find where a corpus disagrees with itself.
- **Options**: LLM pairwise judging (costly, unreproducible); NLI models
  (new dependency, unmeasured here); lexical claim comparison (frozen
  evidence map).
- **Choice**: frozen deterministic map (polarity + numeric conflict on
  overlapping claims) + platform surfacing policy for KB-wide scans:
  substantive-claim filter and Jaccard ≥0.35.
- **Evidence**: unit/integration tests (planted 12% vs 41% pair detected,
  chunk-cited); live browser run detected the planted pair and, after the
  filter fix, stopped reporting URL-fragment noise on a real résumé KB.
- **Limits**: lexical — misses paraphrased contradictions, can flag
  compatible numbers in different contexts if overlap is high. Output is
  labelled triage, always with both passages shown.

## D4. Topic discovery: leader clustering over stored embeddings
- **Problem**: group chunks into interpretable topics without new models.
- **Options**: k-means (needs k, less deterministic labelling); LDA/NMF
  (new deps); greedy leader clustering + TF-IDF labels.
- **Choice**: leader clustering (cosine ≥0.55 embeddings; lexical ≥0.30
  fallback), TF-IDF head terms excluding pure numerics.
- **Evidence**: live run grouped the two trial chunks (2 docs) separately
  from the garden chunk (singleton), labels from head terms.
- **Limits**: representative-vector (not centroid) assignment; threshold
  fixed by judgement, not swept — a lab experiment candidate (I-29 kin).

## D5. Temporary heuristics kept honest: retrieval confidence
- **Problem**: users need a quick "how strong was retrieval?" signal.
- **Choice**: deterministic heuristic (fill × score-spread × support
  fraction, abstention-scaled), labelled `heuristic_estimate` everywhere.
- **Evidence**: monotonic sanity (answered > abstained in tests/live).
- **Limits**: **not calibrated**; do not quote as probability. I-28 gates
  promotion.

## D6. Deferred techniques (evidence gates, not rejections)
- **Graph multi-hop (I-09)**, **HyDE (I-12)**, **contextual retrieval
  (I-13)**, **cross-encoder rerank (I-15)**, **adaptive routing (I-11)**:
  each must beat the frozen/platform baseline inside the Evaluation Lab on a
  labelled set before UI exposure. The frozen sensitivity program already
  showed several "obvious" tweaks land within CI noise — hence the gate.
- **Agents vs deterministic pipelines (platform observation)**: agent runs
  cost 3–10× a single RAG call (multi-step) and are justified only for
  multi-hop/research tasks; contradiction *detection* is deterministic, the
  agent merely narrates the map.

## D7. Embedding/provider independence
- **Choice**: embeddings stored per chunk with model id; KB pins its
  embedding model; changing it requires re-ingestion (documented). Mock
  hashing embeddings exist only for harness tests and are labelled as such
  in results — never presented as semantic quality.
