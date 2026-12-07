# Innovation Discovery — 34 opportunities for RAG Studio

Generated from repository reconnaissance (what the frozen core and platform
already do unusually well: measured retrieval, fail-closed citation
validation, deterministic evidence maps) and the gaps users hit after the
first question. Dimension key: **A** knowledge intelligence · **B** advanced
retrieval · **C** research/evidence · **D** agentic workflows ·
**E** multimodal · **F** developer/researcher experience. Full per-idea
engineering fields are in `IDEA_CATALOG.md`; scores in
`IDEA_SELECTION_REPORT.md`.

## A. Knowledge intelligence

- **I-04 Knowledge Intelligence suite** *(selected, high)* — Problem: after
  upload, users cannot see disagreements, thin coverage, or stale spans in
  their KB. Behaviour: KB-wide contradiction scan, topic discovery, gap
  analysis (abstentions, single-source topics, never-retrieved chunks),
  temporal coverage, and citation-grounded research briefs — every finding
  chunk-cited. Workflow: pick KB → run analysis → inspect cited passages →
  fix the corpus. Differs: existing features answer questions; this analyses
  the corpus itself.
- **I-07 Knowledge graph extraction** *(selected, medium)* — Entities/
  relationships with provenance, visualised and filterable; answers
  "how is X connected" that chunk chat handles poorly.
- **I-16 Source credibility scoring** — Per-document trust signals (venue,
  recency, corroboration count) shown next to citations. Risk: credibility
  heuristics can encode bias; needs transparent, editable signals.
- **I-17 Auto research-question generation** — From topics/gaps, propose
  questions the corpus can/can't answer, turning gaps into an exploration
  queue for researchers and students.
- **I-18 Knowledge evolution tracking** — Document versions already exist;
  surface *what changed* between versions (claims added/removed/contradicted)
  as a diff timeline for analysts tracking a developing topic.
- **I-33 Scheduled insights digest** — Periodic push summary of new
  contradictions/gaps. Its deterministic subset shipped inside I-04; push
  scheduling deferred (low differentiation).

## B. Advanced retrieval intelligence

- **I-02 Grounded hybrid RAG, fail-closed** *(selected, high)* — The trust
  core: BM25+dense RRF, containment-validated citations, abstention,
  per-answer traces. Frozen-core measured; this mission adds labelled
  retrieval-confidence estimates on traces/responses.
- **I-09 Graph-enhanced multi-hop retrieval** *(experimental)* — Traverse
  the knowledge graph to gather second-hop chunks. Gate: must beat hybrid
  RRF on a measured benchmark first.
- **I-11 Adaptive strategy selection** — Pick dense/BM25/hybrid/rewrite per
  query from features (length, entities, numbers). Promising, but needs a
  labelled query set; the Evaluation Lab can generate that evidence.
- **I-12 HyDE** — Answer with a hypothetical document embedding. Cheap to
  try; literature shows mixed gains on factual corpora — measure before use.
- **I-13 Contextual retrieval** — Prepend chunk-context summaries at index
  time (Anthropic technique). Real reported gains, but adds indexing cost
  and a model dependency; candidate for a lab experiment.
- **I-14 Self-query metadata retrieval** — LLM turns language into metadata
  filters ("papers from 2023 about X"). Platform already supports metadata
  filters in retrieval config; the NL front-end is the missing piece.
- **I-15 Cross-encoder reranking models** — True cross-encoders vs current
  LLM-rerank option. Needs a hosted/local model; latency/quality trade-off
  must be measured on SciFact-scale data.
- **I-28 Confidence calibration research** — Turn today's heuristic
  confidence into a calibrated estimate via labelled runs (Platt/isotonic).
  Research-grade; gated on dataset size.
- **I-29 Semantic chunking quality lab** — Semantic strategy exists; the
  idea is a *comparison lab* (same doc × strategies → retrieval metrics) so
  chunking choices become measured decisions, not defaults.
- **I-30 Deterministic query decomposition** — Split compound questions
  into sub-queries without an LLM (agent planning already does an LLM
  variant for research tasks); cheaper and reproducible.

## C. Research & evidence intelligence

- **I-03 Evaluation Laboratory** *(selected, high)* — Datasets with
  ground-truth chunk/doc relevance, measured Recall@K/P@K/MRR/nDCG,
  citation-support rate, bootstrap CIs, experiment comparison, frozen
  SciFact import. LLM-judged scores kept in a separate, labelled lane.
- **I-19 Synthetic evaluation dataset generation** — Draft eval cases from
  chunks (question + relevant ids), human-approved before use. Bootstrap
  problem for new KBs; quality risk if unreviewed — hence human gate.

## D. Agentic knowledge workflows

- **I-06 Agentic research workflows** *(selected, medium)* — Bounded
  LangGraph agents (research/summarize/compare/extract/contradiction/
  report) with allowlisted tools, step/time caps, traced steps.
- **I-22 Human-in-the-loop review queues** — Pause agent/report runs for
  approval of consequential outputs (exports, deletions). Fits regulated
  users; adds UX surface that must stay simple.
- **I-23 Multi-agent debate verification** — Prover/critic agents argue
  over claims. Intellectually attractive; cost/latency and unclear gain
  over the deterministic evidence map make it experimental-grade.
- **I-34 NL-to-pipeline generation** — "Build me a reranked hybrid
  pipeline" → generated component config, user-reviewed before saving.
  Delightful onboarding; correctness of generated configs must be validated
  server-side (validator already exists).

## E. Multimodal intelligence

- **I-10 Multimodal ingestion incl. OCR** *(experimental)* — Scanned PDFs,
  tables, images, audio. Gate: measured parser evaluation (extraction
  accuracy on labelled pages) before shipping any extractor.
- **I-24 Audio/video ingestion** — Transcription (provider ASR roles exist
  in the model registry design) then treat transcripts as documents.
- **I-25 Table/chart structure extraction** — Tables as first-class chunks
  (row-aware retrieval, numeric answers). High value for analysts; needs
  the I-10 measurement gate.

## F. Developer & researcher experience

- **I-01 BYOAI multi-provider platform** *(selected, high)* — Encrypted
  keys, capability discovery, independent chat/embedding/judge models
  across mock/OpenAI-compatible/Anthropic/Gemini/local stacks.
- **I-05 Pipeline Studio** *(selected, high)* — Versioned executable
  pipelines with a visual component editor; every control changes real
  execution.
- **I-08 Developer platform** *(selected, medium)* — Scoped API keys,
  HMAC-signed webhooks, usage/audit, export/import. Turns the UI product
  into a platform others can build on.
- **I-20 Prompt playground + versioning** — Try system-prompt variants
  against a KB with instant citation-support diffing; save versions with
  pipelines. Engineers ask for this constantly; moderate build.
- **I-21 Cost-aware model routing** — Route by task cost/quality policy
  (cheap model for rewrites, strong for synthesis). Usage records already
  capture tokens/cost substrate.
- **I-26 Connector ecosystem** — Notion/Slack/Drive sync. Useful, but each
  connector is ongoing auth/API maintenance; deferred behind URL/API/ZIP.
- **I-27 Browser capture extension** — One-click save page → KB. Nice
  capture UX; distribution/maintenance cost high for one maintainer.
- **I-31 Federated cross-workspace search** — Search across workspaces you
  belong to. Conflicts with strict tenant isolation ergonomics; multi-KB
  search already covers the common case.
- **I-32 Voice chat mode** — Speak questions, hear answers. Accessibility
  plus; depends on provider ASR/TTS availability, uneven across vendors.

## Cross-cutting observation

The platform's unfair advantage is not any single technique — it is the
*evidence discipline* (frozen benchmarks, fail-closed citations,
measured-vs-judged separation). Every selected innovation extends that
discipline to a new surface (corpus analysis, agents, developer APIs)
instead of borrowing competitors' feature lists. Ideas that could not be
evidence-gated (I-09, I-10, I-23) were explicitly parked as experiments
rather than shipped as claims.
