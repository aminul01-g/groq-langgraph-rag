# Product Strategy — RAG Studio

## Positioning

RAG Studio is a **provider-agnostic AI knowledge intelligence platform**: users bring their own model providers and keys, organise private documents into knowledge bases, and interact with them through grounded chat, configurable retrieval pipelines, agents, and a developer API — with every execution inspectable.

The differentiation is not "another chat with PDFs". It is the combination of:

1. **BYOAI with honest capability reporting** — any OpenAI-compatible endpoint, Anthropic, Gemini, Groq, OpenRouter, Ollama, Hugging Face, or local embeddings, with per-provider capability flags instead of pretending every provider does everything.
2. **Measurable retrieval** — the platform ships on a frozen, externally benchmarked retrieval core (BEIR SciFact, checksums recorded) and an evaluation laboratory where new configurations must beat the baseline with reproduced numbers, never marketing claims.
3. **Citation-verified grounding** — generated sentences must carry chunk IDs and pass mechanical containment validation, or the system abstains. Paraphrase is allowed, fabrication is not.
4. **Deep observability** — every execution leaves a trace: rewritten query, hits with scores, assembled context, stage timings, tokens, model. "Why did it say that?" is always answerable.
5. **Beginner-simple, expert-deep** — one coherent UI: a new user can register, connect a provider, upload and ask in minutes (mock provider seeded), while experts get chunking strategies, hybrid weights, reranking, pipeline versions, experiment comparison, and full API parity.

## Audiences

| Audience | Primary jobs | Design consequences |
|---|---|---|
| Beginner / knowledge worker | Chat with my documents; trust the answer | Sensible defaults everywhere; mock-provider onboarding; citations + source preview on every answer; abstention over confident guessing |
| Researcher / AI engineer | Compare retrieval strategies reproducibly | Frozen baseline + experiment lab; per-stage traces; chunk inspector; pipeline versions; exportable results |
| Developer | Embed RAG into their own app | REST parity with the UI (API keys with scopes, OpenAPI), webhooks for async events, SSE streaming |

## Landscape (positioning references, not imitation)

- **Dify** (dify.ai) — strong workflow/app-builder platform; RAG Studio differentiates on measured retrieval, citation validation, and evaluation-first design rather than app hosting.
- **AnythingLLM** (Mintplex Labs) — approachable local-first chat with documents; RAG Studio targets multi-user workspaces, provider breadth, traces and evaluation depth.
- **LlamaIndex / LangChain / LangGraph** — developer frameworks; RAG Studio is a product built *on* such primitives (LangGraph where it earns its keep), not a framework.
- **Haystack** (deepset) — pipeline-centric NLP framework; RAG Studio borrows the component-and-pipeline mental model for its configurable pipelines.
- **RAGFlow** — document-understandingfocused RAG engine; RAG Studio's ingestion/chunk-inspector aims at similar transparency, with template-guided chunking choices instead of one canonical parser.
- **Open WebUI** — polished multi-provider chat front-end; RAG Studio adds knowledge-base lifecycle, pipelines and evaluation behind the chat.
- **Qdrant / ChromaDB** — vector stores; RAG Studio treats them as interchangeable adapters behind one interface (pgvector default, Qdrant/FAISS available), never as identity.

Sources consulted at strategy level: official product documentation and repositories for the above (dify.ai/docs, github.com/Mintplex-Labs/anything-llm, haystack.deepset.ai, ragflow.io, docs.openwebui.com, qdrant.tech, chromaDB docs), BEIR benchmark (Thakur et al., 2021), RRF (Cormack et al., 2009), and the RAGAS evaluation literature (Es et al., 2023) for metric concepts.

## What we deliberately do *not* do

- No hosted model billing or vendor lock-in; users hold their own keys.
- No decorative workflow canvas: every pipeline component executes server-side.
- No fabricated analytics: every number in the UI comes from executed work or recorded usage (labelled estimates where providers don't report).
- No technique adoption by fashion: HyDE, contextual retrieval, self-query, graph-enhanced retrieval etc. are documented candidates (see `TECHNICAL_RESEARCH.md`) adopted only with a baseline-measurable weakness and a reproduced experiment.
- No training/fine-tuning scope: this is retrieval + generation orchestration, not model training.

## Roadmap logic

Core workflow first (register → provider → KB → ingest → ask with citations → trace → evaluate → API), then depth (agents, graph), then hardening (live-provider verification, browser E2E, Docker verification). Advanced modules never block the core path; partial features are labelled partial in `IMPLEMENTATION_REPORT.md`.
