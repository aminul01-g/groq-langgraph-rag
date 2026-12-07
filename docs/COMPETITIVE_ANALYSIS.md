# Competitive Analysis

Positioning-level comparison from public documentation (accessed
2026-12-07). Legend: ● strong/present · ◐ partial · ○ absent/unclear.
RAG Studio column reflects *verified* behaviour in this repo (live-tested
where marked in USER_SIMULATION_AND_UX_TESTING.md).

| Capability | RAG Studio | Dify | Flowise | AnythingLLM | Kotaemon | RAGFlow | LlamaIndex/Haystack |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| BYOAI multi-provider + model roles | ● | ● | ● | ◐ | ◐ | ◐ | ● (framework) |
| Encrypted key storage, scoped API keys | ● | ◐ | ○ | ○ | ○ | ○ | — |
| Multi-KB + chunk inspector | ● | ● | ◐ | ● | ● | ● | ◐ |
| Multiple chunking strategies | ● | ◐ | ◐ | ◐ | ◐ | ● | ● |
| Hybrid/BM25/dense + rerank options | ● | ● | ● | ◐ | ● | ● | ● |
| Fail-closed citation validation + abstention | ● | ○ | ○ | ○ | ◐ | ◐ | ○ |
| Per-answer traces (stages/scores/tokens) | ● | ◐ | ◐ | ○ | ◐ | ◐ | ◐ (tracing ext.) |
| Evaluation lab w/ measured-vs-judged split | ● | ◐ | ○ | ○ | ○ | ◐ | ◐ (external tools) |
| Frozen public benchmark lineage | ● | ○ | ○ | ○ | ○ | ○ | ◐ |
| Visual pipeline builder (executable) | ● | ● | ● | ○ | ○ | ◐ | ◐ (code-first) |
| Agents over KBs (bounded, traced) | ● | ● | ● | ◐ | ○ | ○ | ● (framework) |
| Knowledge graph extraction UI | ● | ○ | ○ | ○ | ○ | ○ | ◐ |
| Corpus intelligence (contradictions/gaps/timeline) | ● | ○ | ○ | ○ | ○ | ○ | ○ |
| Research briefs w/ evidence map | ● | ○ | ○ | ○ | ○ | ○ | ○ |
| Self-host single-node install | ● | ◐ | ● | ● | ● | ◐ | ● |
| Deep PDF/layout parsing | ◐ | ◐ | ○ | ◐ | ◐ | ● | ◐ |
| OCR/multimodal | ○ | ◐ | ○ | ◐ | ○ | ◐ | ◐ |

## Reading the matrix honestly

- **Where RAG Studio is genuinely distinctive**: fail-closed citation
  validation as product behaviour (I-02), the measured/judged eval split
  with a frozen public baseline (I-03), and corpus-level intelligence
  (I-04). No surveyed product bundles all three.
- **Where competitors are stronger**: RAGFlow's deep document parsing;
  Dify/Flowise ecosystem & plugin breadth; visual-builder polish and
  community size; enterprise permissioning (Glean-class, not tabled).
- **Where RAG Studio is behind**: OCR/multimodal (I-10, evidence-gated),
  connector ecosystem (I-26), scheduling/digests (I-33), free-form canvas
  editing polish. These are documented roadmap items, not hidden gaps.
- **Framework vs product**: LlamaIndex/Haystack/LangGraph are substrates;
  three of RAG Studio's layers (retrieval, agents) build on that tradition
  while adding the productised evidence discipline above.

## Strategic implication

Compete on *verifiable trust + corpus intelligence for technical users*,
not on builder plug-in counts or parser depth in the near term. The
Evaluation Lab doubles as the arbiter: any future catch-up feature (OCR,
rerankers, HyDE) must win there before it ships in the UI.
