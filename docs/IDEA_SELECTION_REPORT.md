# Idea Selection Report — RAG Studio Innovation Mission

## Method

All 34 catalogued ideas (`docs/IDEA_CATALOG.md`) were scored 0–10 on seven
criteria with fixed weights: **User value 20% · Differentiation 20% ·
Feasibility 15% · ML engineering depth 15% · Practical usefulness 15% ·
Long-term potential 10% · Operational sustainability 5%**. Weighted totals
below were computed programmatically from the criterion scores (no manual
arithmetic). Selection then applied three gates on top of the ranking:

1. **Coherence** — the selected set must form one product (foundation →
   engineering → intelligence), not a feature pile.
2. **Evidence gate** — ML-heavy ideas ship in the core only when a measured
   baseline exists to beat; otherwise they are *experimental* and blocked
   until a benchmark justifies them (I-09 graph retrieval, I-10 OCR/multimodal).
3. **Sequencing** — foundation first (Priority 1), then advanced engineering,
   then knowledge intelligence, then developer ecosystem, per the mission.

## Scores (all 34 ideas)

Weights: UV 20 · DIFF 20 · FEAS 15 · ML 15 · PRACT 15 · LONG 10 · OPS 5.

| ID | Idea | UV | DIFF | FEAS | ML | PRACT | LONG | OPS | Weighted | Selection |
|---|---|---|---|---|---|---|---|---|---|---|
| I-01 | BYOAI multi-provider platform | 9 | 9 | 8 | 6 | 9 | 9 | 8 | **8.35** | High |
| I-02 | Grounded hybrid RAG, fail-closed citations | 9 | 9 | 8 | 9 | 9 | 8 | 7 | **8.65** | High |
| I-03 | Evaluation Laboratory (measured vs judged) | 8 | 10 | 8 | 9 | 8 | 9 | 8 | **8.65** | High |
| I-04 | Knowledge Intelligence suite | 8 | 10 | 7 | 8 | 8 | 9 | 7 | **8.30** | High |
| I-05 | Pipeline Studio (versioned components) | 8 | 7 | 8 | 6 | 9 | 8 | 8 | **7.65** | High |
| I-06 | Agentic research workflows | 8 | 8 | 7 | 8 | 7 | 8 | 6 | **7.60** | Medium |
| I-07 | Knowledge graph extraction | 7 | 8 | 7 | 7 | 7 | 8 | 6 | **7.25** | Medium |
| I-08 | Developer platform (keys/webhooks/usage) | 7 | 6 | 9 | 4 | 9 | 8 | 8 | **7.10** | Medium |
| I-09 | Graph-enhanced multi-hop retrieval* | 7 | 9 | 4 | 9 | 6 | 8 | 4 | **7.05** | Experimental |
| I-10 | Multimodal ingestion incl. OCR* | 8 | 8 | 4 | 8 | 7 | 8 | 4 | **7.05** | Experimental |
| I-11 | Adaptive retrieval strategy selection | 7 | 7 | 5 | 8 | 6 | 7 | 5 | **6.60** | — |
| I-12 | HyDE hypothetical documents | 6 | 6 | 6 | 8 | 6 | 6 | 6 | **6.30** | — |
| I-13 | Contextual retrieval prefixes | 7 | 7 | 6 | 8 | 7 | 7 | 6 | **6.95** | — |
| I-14 | Self-query metadata retrieval | 6 | 6 | 7 | 6 | 7 | 6 | 7 | **6.35** | — |
| I-15 | Cross-encoder reranking models | 7 | 5 | 7 | 8 | 8 | 7 | 6 | **6.85** | — |
| I-16 | Source credibility scoring | 7 | 8 | 4 | 6 | 6 | 7 | 5 | **6.35** | — |
| I-17 | Auto research-question generation | 6 | 8 | 7 | 7 | 6 | 7 | 7 | **6.85** | — |
| I-18 | Knowledge evolution / change tracking | 7 | 8 | 6 | 6 | 7 | 8 | 6 | **6.95** | — |
| I-19 | Synthetic evaluation dataset generation | 7 | 7 | 6 | 7 | 8 | 7 | 6 | **6.95** | — |
| I-20 | Prompt playground + versioning | 7 | 6 | 8 | 5 | 8 | 7 | 8 | **6.85** | — |
| I-21 | Cost-aware model routing | 6 | 7 | 6 | 6 | 8 | 8 | 7 | **6.75** | — |
| I-22 | Human-in-the-loop review queues | 6 | 7 | 6 | 6 | 7 | 7 | 6 | **6.45** | — |
| I-23 | Multi-agent debate verification | 6 | 8 | 5 | 8 | 5 | 7 | 4 | **6.40** | — |
| I-24 | Audio/video ingestion + transcription | 7 | 7 | 5 | 8 | 6 | 8 | 5 | **6.70** | — |
| I-25 | Table/chart extraction intelligence | 7 | 7 | 5 | 8 | 7 | 8 | 5 | **6.85** | — |
| I-26 | Connector ecosystem (Notion/Slack/Drive) | 8 | 5 | 5 | 4 | 8 | 7 | 6 | **6.15** | — |
| I-27 | Browser capture extension | 6 | 6 | 6 | 4 | 7 | 7 | 7 | **6.00** | — |
| I-28 | Confidence calibration research | 6 | 8 | 5 | 9 | 5 | 7 | 6 | **6.65** | — |
| I-29 | Semantic chunking quality lab | 6 | 6 | 7 | 7 | 7 | 6 | 7 | **6.50** | — |
| I-30 | Deterministic query decomposition | 7 | 7 | 6 | 8 | 7 | 7 | 6 | **6.95** | — |
| I-31 | Federated cross-workspace search | 5 | 6 | 4 | 5 | 6 | 6 | 4 | **5.25** | — |
| I-32 | Voice chat mode | 5 | 6 | 7 | 6 | 6 | 6 | 6 | **5.95** | — |
| I-33 | Scheduled KB insights digest | 7 | 7 | 8 | 5 | 8 | 7 | 8 | **7.05** | — |
| I-34 | NL-to-pipeline generation | 6 | 8 | 5 | 7 | 6 | 7 | 6 | **6.50** | — |

## Selected: 5 high · 3 medium · 2 experimental

### High priority (core, implemented first)

1. **I-02 Grounded hybrid RAG with fail-closed citations** — the product's
   trust core. Built on the frozen measured core (BM25/dense/RRF + containment
   validation + abstention); every answer inspectable. *Status: implemented.*
2. **I-03 Evaluation Laboratory** — measured vs LLM-judged separation and the
   frozen SciFact baseline import make quality claims auditable; competitors
   typically expose scores without this discipline. *Status: implemented.*
3. **I-01 BYOAI multi-provider platform** — encrypted keys, capability-aware
   adapters (mock/OpenAI-compatible family/Anthropic/Gemini/local fastembed),
   independent chat/embedding/judge model selection. *Status: implemented;
   Groq live-verified, others contract-tested.*
4. **I-04 Knowledge Intelligence suite** — KB-wide contradiction scan, topic
   discovery, knowledge gaps, temporal coverage, research briefs, built in
   this mission on the deterministic evidence map. *Status: implemented and
   live-verified in the browser (see USER_SIMULATION_AND_UX_TESTING.md).*
5. **I-05 Pipeline Studio** — versioned, executable pipeline templates with a
   visual component editor; configuration changes actually change execution.
   *Status: implemented.*

### Medium priority (implemented after the core path)

6. **I-06 Agentic research workflows** — bounded LangGraph workflows
   (research/summarize/compare/extract/contradiction/report) with allowlisted
   tools and traced steps. *Status: implemented.*
7. **I-07 Knowledge graph** — LLM/heuristic entity-relationship extraction
   with chunk provenance and grounded visualisation. *Status: implemented.*
8. **I-08 Developer platform** — scoped API keys, HMAC-signed webhooks, usage
   records, audit log, workspace export. *Status: implemented.*

### Experimental (evidence-gated, NOT in the core product)

9. **I-09 Graph-enhanced multi-hop retrieval** — scored high on
   differentiation/ML depth but feasibility is low and the frozen baseline
   gives no evidence yet that graph traversal beats hybrid RRF on our
   benchmarks. Gate: a SciFact/graph benchmark experiment must show a measured
   gain before any UI exposure. *Status: designed, not implemented.*
10. **I-10 Multimodal ingestion (OCR, tables, audio)** — high user value, but
    OCR/table extraction needs its own measured parser evaluation; shipping an
    unmeasured extractor would violate the measurement-first rule. Text-layer
    PDFs/DOCX/etc. ship now; scanned PDFs fail explicitly. *Status: designed,
    not implemented.*

## Why some high scorers were not selected

- **I-33 (insights digest, 7.05)** overlaps I-04; its deterministic subset
  (gaps/topics/timeline) shipped *inside* I-04. The scheduled-digest remainder
  (push notifications) is deferred as low differentiation.
- **I-13/I-15/I-30 (≈6.85–6.95)** are incremental retrieval refinements. The
  frozen sensitivity studies showed several such techniques within noise of
  the baseline; they must earn promotion through the Evaluation Lab first.
- **I-26 connectors (6.15)** score on usefulness but each connector is a
  maintenance liability (auth, API churn) disproportionate to a single-node
  deployment; URL/ZIP/API ingestion covers the immediate need.

## Classification honesty

No selected idea is claimed globally novel. I-02/I-03 are *differentiated
product experience* (standard components, unusually rigorous evidence
discipline). I-04 is *potentially novel as a bundle*: KB-wide deterministic
contradiction/gap/temporal analysis with chunk-level provenance in one
provider-agnostic UI — individual techniques exist elsewhere. I-09/I-10
remain *unvalidated hypotheses* until measured.
