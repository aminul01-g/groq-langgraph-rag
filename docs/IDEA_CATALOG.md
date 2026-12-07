# Idea Catalog — 34 ideas with engineering fields

Compact field key — **P** problem · **U** users · **B** behaviour/workflow ·
**V** value/differentiation · **F** feasibility · **A** architecture ·
**M** models/tech · **D** data needs · **Cx** complexity · **$** op. cost ·
**R** risks · **S** success criteria · **Class**: STD standard · INC
incremental · DIF differentiated experience · NOV potentially novel · HYP
unvalidated hypothesis. Scores: `IDEA_SELECTION_REPORT.md`.

## Selected

### I-01 BYOAI multi-provider platform — High — INC→DIF
- **P** Users locked to one vendor/API key in env. **U** everyone. **B**
  Settings→Providers: add key, test connection, discover models, assign
  chat/embedding/judge defaults; keys encrypted, never re-rendered. **V**
  Freedom + privacy; differentiator vs single-vendor demos. **F** High
  (adapter pattern proven). **A** `providers.py` adapters + capability
  flags; `resolvers.py`. **M** HTTP adapters per vendor shape; local
  fastembed. **D** none (user keys). **Cx** Med. **$** user-borne.
  **R** vendor API drift; capability mislabelling (fixed live for Groq
  ASR/TTS/embeddings). **S** connect+test+chat per provider family;
  Groq live-verified, others contract-tested. **Class** DIF.

### I-02 Grounded hybrid RAG, fail-closed citations — High — DIF
- **P** Fluent answers with invented citations. **U** all. **B** Hybrid
  retrieval → evidence assembly → generation constrained to evidence;
  sentences failing containment dropped or answer abstains; confidence +
  trace per answer. **V** Trust = product core. **F** High (frozen core).
  **A** `retrieval.py` over `grounded` BM25/RRF/validation. **M** any chat/
  embedding provider. **D** KB content. **Cx** Med. **$** generation tokens.
  **R** lexical containment rejects good paraphrases (documented).
  **S** frozen SciFact numbers preserved; abstention behaviour measured on
  SQuAD; live Groq answers cite validly. **Class** DIF.

### I-03 Evaluation Laboratory — High — DIF
- **P** "RAG quality" claims nobody can reproduce. **U** researchers,
  engineers. **B** Build datasets (chunk/doc relevance labels) → run
  experiments → measured metrics + CIs; optional LLM-judged lane labelled
  `*_llm_judged`; compare configs; import frozen baseline. **V** Evidence
  discipline competitors rarely expose. **F** High. **A** `evaluations.py`
  + frozen `metrics`. **M** task models + optional judge. **D** labelled
  cases. **Cx** Med. **$** run tokens. **R** tiny datasets → wide CIs
  (reported, not hidden). **S** experiments reproducible from recorded
  config; frozen import matches artifacts. **Class** DIF.

### I-04 Knowledge Intelligence suite — High — NOV (as bundle)
- **P** Users can't see corpus-level disagreement/gaps/staleness. **U**
  researchers, analysts, students. **B** Per-KB: contradiction scan
  (claim map), topic discovery, gap analysis, temporal coverage; plus
  research briefs across KBs. All chunk-cited. **V** Analyses the corpus,
  not just questions. **F** High (deterministic, no new models except
  brief synthesis via existing agent). **A** `insights.py` over chunks/
  traces/entities + frozen evidence map. **M** embeddings already stored;
  agent chat for briefs. **D** ingested KB. **Cx** Med. **$** brief tokens
  only. **R** lexical false positives — mitigated by fragment filter +
  Jaccard ≥0.35 surfacing threshold (found live, see BUGS_AND_FIXES).
  **S** live trial-pair detected with citations; gaps reflect real
  abstentions; brief sourced. **Class** NOV (bundle).

### I-05 Pipeline Studio — High — INC
- **P** Retrieval config scattered/implicit. **U** engineers. **B**
  Templates → ordered components (search/rewrite/rerank/generator…) edited
  visually, saved as versions, executed server-side with traces. **V**
  Configuration that visibly IS execution. **F** High. **A**
  `config_from_pipeline`, component editor UI. **M** none new. **D** none.
  **Cx** Med. **$** execution tokens. **R** component drift (validator
  guards). **S** edited pipeline produces measurably different retrieval.
  **Class** INC.

### I-06 Agentic research workflows — Medium — INC
- **P** Multi-step research doesn't fit one-shot RAG. **U** researchers.
  **B** Pick task (research/report/compare/extract/contradiction/
  summarize) → bounded LangGraph run (plan/retrieve/synthesize), steps
  traced, abstention in plain language. **V** Inspectable agency without
  autonomy theatre. **F** High. **A** `agents.py`, allowlisted tools,
  180s/step caps. **M** chat model. **D** KBs selected. **Cx** Med-High.
  **$** multi-call tokens. **R** prompt injection via docs — evidence
  framed as data; no code tool. **S** runs complete with traces; raw
  sentinel never shown (fixed live). **Class** INC.

### I-07 Knowledge graph extraction — Medium — STD/INC
- **P** Relationships invisible in chunk chat. **U** researchers, analysts.
  **B** Extract entities/relations with chunk provenance → filterable
  graph UI. **V** Exploration surface; feeds future I-09. **F** High.
  **A** `graph_service.py`. **M** chat model or heuristic. **D** KB.
  **Cx** Med. **$** extraction tokens. **R** hallucinated edges — mitigated
  by evidence text + confidence stored. **S** live extraction (16 rels)
  rendered with sources. **Class** INC.

### I-08 Developer platform — Medium — STD
- **P** UI-only products are dead ends for builders. **U** developers.
  **B** Scoped API keys, HMAC webhooks, usage/audit, workspace export,
  REST parity with UI actions. **V** Turns product into platform. **F**
  High. **A** `routes/platform.py`, `webhooks.py`. **M** none. **D** none.
  **Cx** Med. **$** negligible. **R** key leakage — hash-at-rest, shown
  once. **S** key-authenticated ask works; webhook deliveries signed.
  **Class** STD.

### I-09 Graph-enhanced multi-hop retrieval — Experimental — HYP
- **P** Multi-hop questions miss second-hop evidence. **U** researchers.
  **B** (Proposed) retrieve → traverse graph → second-hop chunks → fuse.
  **V** Potentially distinctive if it measurably wins. **F** Low-Med.
  **A** retrieval + Entity/Relationship models. **M** embeddings.
  **D** labelled multi-hop set (must build). **Cx** High. **$** extra
  retrieval passes. **R** graph noise degrading precision; unproven gain.
  **S** gate: beat hybrid RRF nDCG/Recall on a held-out multi-hop set.
  **Class** HYP — not shipped.

### I-10 Multimodal ingestion incl. OCR — Experimental — HYP
- **P** Scanned PDFs/tables/audio excluded today (explicit failure).
  **U** analysts, researchers. **B** (Proposed) OCR/table/audio adapters
  behind ingestion with per-page confidence. **V** Broadens corpus types.
  **F** Low-Med (sidecar dependency). **A** new parser adapters in
  `parsers.py` shape. **M** OCR/ASR models TBD by evaluation. **D**
  labelled extraction test pages. **Cx** High. **$** compute per page.
  **R** silent extraction errors poisoning retrieval. **S** gate: measured
  extraction accuracy ≥ threshold on labelled pages. **Class** HYP.

## Not selected (documented, scored, deferred with reasons)

### I-11 Adaptive strategy selection — B — 6.60 — INC
P: one strategy fits poorly across query types. B: feature-based router
over dense/BM25/hybrid/rewrite. A: router in `retrieval.py` feeding
existing strategies. M: lightweight classifier/rules. D: labelled queries
absent — blocker. Cx High. R: router errors worse than fixed hybrid. S:
router beats best fixed strategy on held-out queries. Deferred: no labels.

### I-12 HyDE — B — 6.30 — INC
P: short queries embed poorly. B: generate hypothetical answer doc, embed
it for retrieval. A: optional rewrite-stage component. M: chat model. D:
eval set. Cx Low-Med. $ extra generation/query. R: hallucinated drift on
factual KBs. S: measured Recall gain on SciFact subset. Deferred: evidence.

### I-13 Contextual retrieval prefixes — B — 6.95 — INC
P: chunks lose document context. B: index-time context blurb per chunk.
A: ingestion enrichment + embedding input. M: LLM at index time. D: none.
Cx Med. $ one-off indexing cost/KB. R: cost at scale; blurb errors. S:
lab A/B vs plain chunks. Deferred: run as Evaluation Lab experiment first.

### I-14 Self-query metadata retrieval — B — 6.35 — INC
P: users must hand-write filters. B: NL→`metadata_filters` via chat model,
shown editable. A: query planner step; filters already supported. M: chat.
D: metadata coverage. Cx Med. R: wrong filters silently narrow results —
mitigate by echoing applied filters. S: filter accuracy on labelled set.

### I-15 Cross-encoder reranking — B — 6.85 — STD
P: LLM rerank is slow/costly. B: local/API cross-encoder over candidates.
A: reranker component alternative. M: cross-encoder model (new dep or API).
D: relevance set. Cx Med. R: model hosting weight. S: latency ≤ LLM-rerank
with ≥ quality on lab set. Deferred behind packaging decision.

### I-16 Source credibility scoring — A — 6.35 — HYP
P: all citations look equal. B: per-doc signals (recency, corroboration,
venue metadata) beside citations. A: doc metadata + insights aggregation.
M: none/heuristic. D: metadata often absent. Cx Med. R: encoding bias,
false authority. S: user study or explicit-signal-only accuracy. Deferred:
high misuse risk.

### I-17 Auto research-question generation — A — 6.85 — INC
P: blank-page problem over big KBs. B: questions from topics/gaps (shown
with expected evidence depth). A: insights + chat model, or template-based.
M: chat. D: KB. Cx Low-Med. $ small. R: generic questions. S: accepted-
question rate in UI. Deferred: nice-to-have atop I-04.

### I-18 Knowledge evolution tracking — A — 6.95 — INC
P: "what changed?" unanswerable. B: version diffs at claim level (added/
removed/contradicted claims per document). A: DocumentVersion + evidence
map diff. M: none (deterministic). D: versioned docs. Cx Med. $ none.
R: noisy diffs on re-chunk. S: diff precision on synthetic version pairs.
Deferred: subset value; versions exist, diff UI pending demand.

### I-19 Synthetic eval dataset generation — C — 6.95 — INC
P: new KBs have no labels. B: draft cases from chunks → human approve →
dataset. A: generator job + review UI in Eval Lab. M: chat. D: KB chunks.
Cx Med. $ generation. R: self-confirming labels if unreviewed. S: reviewed
cases' inter-annotator agreement. Deferred: human-review UX not yet built.

### I-20 Prompt playground + versioning — F — 6.85 — STD
P: prompt tuning is blind. B: variant editor + side-by-side citation-
support diff over sample questions; versions saved with pipelines.
A: generation config + trace compare. M: chat. D: sample questions.
Cx Med. $ run tokens. R: overfitting to samples. S: playground adoption.
Deferred: pipeline editor covers part today.

### I-21 Cost-aware model routing — F — 6.75 — INC
P: strong model everywhere wastes budget. B: per-stage policies (cheap
rewrite/judge, strong synthesis) with cost caps. A: resolvers + usage
records substrate exists. M: multiple registered models. D: none. Cx Med.
$ saves money. R: quality regression invisible without eval. S: cost down,
lab metrics flat. Deferred: needs I-03 runs to validate policies.

### I-22 Human-in-the-loop review queues — D — 6.45 — INC
P: consequential agent outputs need approval. B: pause-and-approve steps
for export/delete/report actions. A: agent state persistence + approvals
table. M: none. D: none. Cx High. $ human time. R: queue UX friction.
S: approval latency acceptable in trials. Deferred: no regulated deploy yet.

### I-23 Multi-agent debate verification — D — 6.40 — HYP
P: single-pass synthesis may miss errors. B: prover/critic/judge agents.
A: LangGraph multi-role. M: chat ×3. D: claims. Cx High. $ 3× tokens.
R: theatre without gain; deterministic evidence map already verifies.
S: must beat evidence-map-only accuracy. Deferred: evidence gate.

### I-24 Audio/video ingestion — E — 6.70 — INC
P: spoken knowledge excluded. B: ASR transcript → document pipeline.
A: parser adapter + provider ASR role. M: ASR (vendor-dependent). D: media.
Cx Med-High. $ transcription. R: diarization/accuracy variance. S:
word-error-rate gate on samples. Deferred with I-10 measurement gate.

### I-25 Table/chart extraction — E — 6.85 — INC
P: tables flatten into prose chunks, numbers lost. B: row-aware chunks +
numeric retrieval. A: parser structure output. M: layout models TBD.
D: labelled tables. Cx High. $ compute. R: structure errors. S: numeric-
answer accuracy vs prose baseline. Deferred with I-10.

### I-26 Connector ecosystem — F — 6.15 — STD
P: content lives in other tools. B: scheduled syncs (Notion/Slack/Drive).
A: connector jobs → ingestion. M: vendor APIs/OAuth (new). D: accounts.
Cx High (each). $ API quotas. R: auth churn, sync conflicts. S: sync
reliability over weeks. Deferred: maintenance/liability ratio.

### I-27 Browser capture extension — F — 6.00 — INC
P: web-clipping friction. B: extension → API key → KB. A: API exists (I-08).
M: none. D: pages. Cx Med (extension packaging). $ none. R: store review/
maintenance. S: captures/day. Deferred: distribution cost.

### I-28 Confidence calibration — B — 6.65 — NOV
P: heuristic confidence uncalibrated. B: fit calibration on labelled runs;
report reliability diagram in Eval Lab. A: offline fit over traces+labels.
M: none (statistics). D: hundreds of labelled runs. Cx Med. $ none.
R: overfit per-KB. S: ECE improvement on held-out runs. Deferred: data size.

### I-29 Semantic chunking quality lab — B — 6.50 — INC
P: chunking chosen by habit. B: same-doc × strategy matrix with retrieval
metrics per cell. A: Eval Lab experiment type. M: embeddings. D: labels.
Cx Med. $ embedding runs. R: compute cost on big docs. S: lab guides a
measured default change. Deferred: needs labelled docs per KB.

### I-30 Deterministic query decomposition — B — 6.95 — INC
P: compound questions retrieve partially. B: rule-based sub-query split
(conjunctions/entities) fused via RRF — no LLM cost. A: rewrite component.
M: none. D: compound-question set. Cx Low-Med. $ none. R: bad splits.
S: Recall gain vs single-query on set. Deferred: agent planning covers
research tasks; chat-path gain unmeasured.

### I-31 Federated cross-workspace search — F — 5.25 — HYP
P: knowledge spans workspaces. B: unified search over memberships.
A: fan-out queries + merge. M: none. D: none. Cx Med. $ fan-out. R:
isolation confusion/leakage perception. S: zero cross-tenant incidents.
Deferred: tenancy clarity first; multi-KB search exists.

### I-32 Voice chat mode — F — 5.95 — STD
P: typing friction/accessibility. B: ASR in, TTS out around chat. A:
provider ASR/TTS roles. M: vendor-dependent. D: none. Cx Med. $ per-min.
R: uneven vendor support. S: task completion parity with text. Deferred:
nice-to-have.

### I-33 Scheduled insights digest — A — 7.05 — INC
P: gaps/contradictions go unnoticed. B: periodic digest (email/webhook)
of I-04 findings. A: scheduler over insights + webhooks (substrate exists).
M: none. D: KB. Cx Low-Med. $ negligible. R: alert fatigue. S: digest→fix
conversion. Deferred: deterministic subset shipped in I-04; push later.

### I-34 NL-to-pipeline generation — D/F — 6.50 — HYP
P: component editor still expert-facing. B: describe intent → generated
validated pipeline config → review/save. A: chat model + existing config
validator. M: chat. D: none. Cx Med. $ generation. R: plausible-but-wrong
configs — validator + diff preview mitigate. S: generated-config acceptance
rate. Deferred: onboarding polish after core.
