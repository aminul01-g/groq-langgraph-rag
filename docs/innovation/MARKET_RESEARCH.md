# Market Research — Groq LangGraph RAG

Research for the evidence-synthesis direction, gathered during this mission. Claims
about competitors are limited to what their public pages/documentation show; where a
capability is uncertain it is marked as such.

## Competitive landscape

| Product | What it does | Relevant strength | Relevant limitation |
|---|---|---|---|
| **NotebookLM** (Google) | Own-corpus workspace over uploaded PDFs, docs, transcripts | Passage highlighting inside its own interface; contradiction-finding marketed | No version history over an argument; no page-level citation you can put in a bibliography; no public index |
| **Elicit** | Open-index literature search and extraction tables | Screens thousands of papers into structured tables | Open index chooses the evidence; not an own-corpus evidence graph |
| **Consensus** | Yes/no/possibly consensus meter over a large paper index | Surfaces how a field splits | Resolves disagreement into a meter; does not show claim-level conflicts in your own corpus |
| **Scite** | Citation-stance classification (supporting / contrasting / mentioning) | 1.6B citation statements; directly addresses "was this later contradicted" | Reception of a paper by others, not disagreement inside a document set; strongest in biomedicine |
| **SciSpace** | PDF reading copilot | Dense PDF comprehension | Not a claim-conflict workflow |
| **ResearchRabbit / Connected Papers** | Citation-graph discovery | Finds adjacent literature | Discovery only; no full-text claims |
| **PaperQA2 / ContraCrow** (FutureHouse, open source) | Agentic RAG over papers, contradiction detection | Reported 2.34 ± 1.99 contradictions/paper, 70% expert-validated | Research-grade, needs paper access; not a product workspace |
| **ChatGPT Deep Research** | Web research agent | Broad reach and long cited reports | Public web only; cannot authenticate into paywalled literature |
| **EVIRAG** (EMNLP 2026, research) | Disagreement-aware scientific RAG: adversarial retrieval, claim disagreement graph, CDA-7 taxonomy | Directly targets "epistemic collapse"; reports ContradictionRecall 0.572 → 0.742 vs vanilla RAG | Research prototype and benchmark, not a product |

## What users value (evidence)

- **Checking a citation in context** rather than trusting a summary. Multiple 2026
  comparisons stress that "every tool says it cites its sources" but they mean four
  different things: URL, paper, passage, or sentence in the citing paper.
- **Preserving disagreement.** The same reviews note that most tools resolve
  disagreement because fluent prose demands one line, while a literature review often
  needs the disagreement itself.
- **Closed-corpus privacy.** NotebookLM-style tools are valued because "you decide what
  goes in, in advance, and the tool never leaves that boundary".
- **Continuity.** A recurring complaint is that answers do not accumulate: a Deep
  Research report "is the end of a run, and the next run starts from nothing".

## Feature classification for our ideas

| Idea | Classification | Evidence |
|---|---|---|
| A01 Evidence Map | **Meaningful improvement / differentiated experience.** Contradiction detection exists in research prototypes (PaperQA2, EVIRAG) and is marketed by a few tools; deterministic offset-verifiable claim pairs in a local-first product is our specific angle. **Not claimed globally unique.** | PaperQA2, EVIRAG, NotebookLM |
| A03 Citation Verification Studio | **Meaningful improvement.** Passage-level citation is common; sentence-level offset verification with adjudication is less so. | 2026 tool comparisons |
| A12 Knowledge Briefing | **Differentiated experience.** Most tools return answers, not an orientation artifact. | Research-OS-style products hint at it |
| A13 Contradiction Timeline | **Potentially novel.** Stance classification (Scite) and temporal supersession exist separately; combining them at claim level is not a standard feature. | Scite, EVIRAG |
| A07 Self-Evaluating Retrieval | **Standard research topic, uncommon in products.** Retrieval confidence/abstention is well studied; productised self-evaluation is rarer. | Pipeline abstention docs |
| A04 Knowledge Graph Explorer | **Standard concept, differentiated execution** in an own-corpus local-first setting. | Research OS, SciSpace |

## Underserved needs

1. The gap between "a citation I can check in the tool" and "a citation I can put in a
   bibliography" (page/offset-level evidence).
2. A workspace that accumulates a structure over months instead of isolated answers.
3. Disagreement preservation without a research-grade setup.
4. Local-first operation for sensitive corpora.

## Differentiation and risks

Our defensible position is **deterministic, verifiable provenance** (content-addressed
chunks + character offsets) combined with **local-first execution**. The risk is that
LLM-based competitors produce richer prose and users may prefer fluency to structure.
We therefore position evidence mapping as a complement to generation, not a replacement,
and we refuse to label lexical conflict detection as entailment.
