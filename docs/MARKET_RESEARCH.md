# Market Research — RAG & knowledge-intelligence ecosystem

Compiled 2026-12-07 from public product documentation and positioning of the
projects below. This is a desk survey of what each tool *offers*, not
hands-on benchmarking of competitors (no competitor instances were run in
this mission; re-verify before making external comparative claims).

## Landscape

### RAG app platforms (end-user products)
- **Dify** — workflow/app platform with RAG, agents, plugin ecosystem;
  strong visual orchestration, opinionated hosting.
- **Flowise** — visual LangChain builder (drag-drop nodes → chatflows).
- **AnythingLLM** — polished document-chat desktop/self-hosted app;
  emphasises simplicity and local models.
- **Kotaemon** (Cinnamon) — RAG UI/framework for document QA with
  citations/hybrid search, research-oriented.
- **RAGFlow** — document-understanding-first RAG engine (deep parsing,
  chunk visualisation), engineering-led positioning.

### Frameworks / builder substrates
- **LangChain / LangGraph** — composable chains and stateful agent graphs;
  the substrate RAG Studio's agents and retrieval borrow patterns from.
- **LlamaIndex** — indexing/retrieval framework, data-loader ecosystem.
- **Haystack** (deepset) — pipeline framework with components, enterprise
  search heritage.

### Vector/data layer
pgvector, Qdrant, Chroma, FAISS/Milvus-class stores: mature, commoditising;
differentiation sits above storage (indexing, retrieval policy, evaluation).

### Evaluation
Dedicated eval tooling (Ragas-style metrics, LangSmith-class tracing)
exists, but is usually a separate product from the RAG app — users stitch
tracing, datasets and scoring together themselves.

### Enterprise knowledge assistants
Glean/Coveo-class products sell permission-aware enterprise search; heavy,
sales-led, opaque retrieval. The underserved middle: self-hostable,
provider-agnostic, *inspectable* tools for individuals/small teams.

## What users praise / complain about (cross-cutting, from public feedback)

Praise: one-click doc chat; visual builders; bringing your own model;
citation display. Recurring complaints: (1) answers that *sound* cited but
aren't verifiable; (2) retrieval opacity — "why this answer?"; (3) quality
claims without reproducible evals; (4) vendor lock-in of keys/data;
(5) pipeline builders that draw boxes but execute something else;
(6) chunking/indexing behaviour invisible until debugging goes wrong.

## Where existing tools still leave work undone

1. **Corpus-level intelligence** — tools answer questions over a corpus;
   almost none analyse the corpus itself (internal contradictions, coverage
   gaps, temporal staleness, never-retrieved content). → I-04.
2. **Evidence discipline in-product** — fail-closed citation validation and
   abstention exist in research code (this repo's frozen core) but are
   rarely a *product* behaviour with per-sentence support states. → I-02.
3. **Measured-vs-judged honesty** — LLM-judge scores are routinely averaged
   into headline quality. Keeping deterministic metrics and judge scores in
   separate labelled lanes is rare. → I-03.
4. **Reproducible experimentation tied to the KB** — eval labs disconnected
   from the actual indexed corpus/pipeline versions. → I-03/I-05.
5. **Provider-agnostic without glue code** — BYOAI is common, but
   capability-aware model roles (chat vs embedding vs judge) with encrypted
   credential handling in a self-hostable single-node install is less so.
   → I-01.

## Classification of RAG Studio's major ideas (per mission taxonomy)

- **Standard capability**: I-08 developer platform, I-15 cross-encoder
  reranking, I-32 voice mode.
- **Incremental improvement**: I-05 pipeline studio, I-06 agents, I-07
  graph, I-12 HyDE, I-13 contextual retrieval, I-30 decomposition.
- **Differentiated product experience**: I-01 BYOAI roles, I-02 grounded
  fail-closed answers, I-03 evaluation laboratory.
- **Potentially novel (as a bundle/approach)**: I-04 corpus-level
  deterministic intelligence (contradiction/gap/temporal) with provenance;
  I-28 confidence calibration *inside* the product loop.
- **Unvalidated hypotheses**: I-09 graph multi-hop, I-10 multimodal/OCR,
  I-16 credibility scoring, I-23 agent debate — explicitly not claimed.

No global-uniqueness claim is made anywhere in this repository: each
technique has prior art; the contribution is the measured, inspectable
integration.
