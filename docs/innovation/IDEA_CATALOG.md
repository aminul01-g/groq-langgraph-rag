# Idea Catalog — Groq LangGraph RAG

Fifteen differentiated product ideas grounded in the repository's actual capabilities
(grounded retrieval core, citation validation, FastAPI serving, Streamlit legacy app,
reproducible BEIR/SQuAD benchmarks). Status refers to this innovation mission.

---

### A01 · Evidence Map & Contradiction Detection
**Problem.** RAG compresses disagreeing sources into one fluent answer ("epistemic collapse"), so users cannot see where the literature conflicts.
**Users.** Researchers, analysts, students, engineers reading documentation sets.
**Solution.** Split retrieved passages into sentences with exact offsets; extract polarity, numbers and key terms; compare every claim pair by token overlap; label pairs supports / contradicts / related; cluster overlapping claims into topics. Exposed as a library, a CLI command and `POST /evidence`.
**Difference.** A deterministic claim graph with verifiable provenance (`chunk_id[start:end]`), not an LLM opinion about disagreement.
**Value.** Makes disagreement the output instead of hiding it; faster literature triage.
**Feasibility.** High. **Tech.** Python, existing chunker/BM25/dense index, no model. **Data.** The user's own corpus only. **Complexity.** M. **Cost.** Negligible (CPU, no tokens).
**Risks.** Lexical overlap misses paraphrased contradictions; negation heuristics are shallow; clustering is only as good as claim segmentation.
**Success measures.** Contradiction precision on a hand-labelled mini-set; every claim offset verifies; latency stays under retrieval latency.
**Status.** Implemented in this mission.

---

### A02 · Temporal Knowledge Retrieval
**Problem.** A corpus mixes 2019 guidance with 2026 guidance and retrieval treats them equally.
**Users.** Researchers, policy analysts, engineers using living documentation.
**Solution.** Extract dates from filenames, front-matter and content; store them on chunks; add recency-weighted ranking and an "as of" filter to `/ask`.
**Difference.** Time becomes a first-class retrieval dimension with an explicit cutoff rather than an implicit bias.
**Value.** Answers reflect the evidence available at a chosen date; stale sources become visible.
**Feasibility.** Medium-high. **Tech.** Python date parsing, ranking weights. **Data.** Dated documents. **Complexity.** M. **Cost.** Negligible.
**Risks.** Wrong extracted dates silently mis-rank; undated documents need an explicit policy.
**Success measures.** On a corpus with known revisions, the newer passage is retrieved for "current" queries and the older one for historical queries.
**Status.** Not implemented; designed.

---

### A03 · Citation Verification Studio
**Problem.** Citation validation today checks sentences against chunks, but there is no way to inspect, quote and repair an unsupported sentence.
**Users.** Anyone who must trust a generated answer.
**Solution.** Persist each sentence's source span; render a side-by-side studio with the exact quote highlighted; allow rejecting a sentence and re-asking with the accepted evidence.
**Difference.** Sentence-level, offset-verifiable evidence with human adjudication instead of a boolean badge.
**Value.** Turns "trust me" into "check this span".
**Feasibility.** High. **Tech.** Existing `parse_cited_sentences`/`validate_citations`, FastAPI, demo HTML. **Data.** Existing traces. **Complexity.** M. **Cost.** Negligible.
**Risks.** Lexical containment is a fabrication floor, not entailment.
**Success measures.** Unsupported sentences are surfaced with a correct span; no fabricated quote passes.
**Status.** Not implemented; designed.

---

### A04 · Knowledge Graph Explorer
**Problem.** The corpus contains relationships (method → dataset → limitation) that flat retrieval never surfaces.
**Users.** Researchers, engineers exploring an unfamiliar codebase or field.
**Solution.** Extract entities and relations with typed patterns and co-occurrence; store a graph; answer "how is X connected to Y" with paths and source chunks.
**Difference.** Path-based explanations across documents rather than top-k passages.
**Value.** Discovery, not lookup.
**Feasibility.** Medium. **Tech.** Rule-based extraction, graph traversal. **Data.** Corpus text. **Complexity.** L. **Cost.** Low.
**Risks.** Extraction noise; a graph UI can imply certainty the extractor does not have.
**Success measures.** Top relation precision on a labelled sample; a user can find a bridge concept in fewer steps than keyword search.
**Status.** Not implemented; designed.

---

### A05 · Research Notebook
**Problem.** Every question starts from zero; evidence and conclusions are not retained.
**Users.** Researchers, students, analysts.
**Solution.** Persistent notebooks holding saved questions, answers, evidence snapshots and notes, exportable to Markdown/BibTeX.
**Difference.** The unit is an evolving argument, not a chat message.
**Value.** Continuity across sessions.
**Feasibility.** High. **Tech.** JSONL/SQLite store, existing trace serialisation. **Data.** User-generated. **Complexity.** M. **Cost.** Negligible.
**Risks.** Storage/privacy; no auth exists on the grounded service yet.
**Success measures.** A notebook can be re-opened and every saved answer reproduces from its stored trace.
**Status.** Not implemented; designed.

---

### A06 · Multi-Agent Research Orchestrator
**Problem.** A single retrieval pass is biased toward the dominant view.
**Users.** Researchers producing a contested-topic review.
**Solution.** Planner decomposes the question, a skeptic retrieves contrary evidence, a synthesizer produces viewpoint-separated output under a token budget, with the full trace recorded.
**Difference.** Adversarial retrieval with an auditable budget, built on the existing trace model.
**Value.** Higher contradiction recall than vanilla RAG.
**Feasibility.** Medium. **Tech.** Existing LangGraph/LangChain legacy stack or a plain workflow. **Data.** Corpus. **Complexity.** L. **Cost.** Several LLM calls per query.
**Risks.** Cost, nondeterminism, hard evaluation; a complex agent graph may be less reliable than a fixed workflow.
**Success measures.** Contradiction recall vs single-pass on a labelled set at equal cost.
**Status.** Not implemented; designed.

---

### A07 · Self-Evaluating Retrieval
**Problem.** The pipeline cannot tell "the corpus does not answer this" from "retrieval failed".
**Users.** All `/ask` consumers.
**Solution.** Estimate sufficiency from query-perturbation stability (retrieve for paraphrases; measure evidence overlap) and coverage of query terms; route to abstain, retry with expansion, or answer.
**Difference.** Retrieval that reports its own uncertainty rather than abstaining only when validation fails.
**Value.** Fewer confident wrong answers; actionable abstention reasons.
**Feasibility.** Medium-high. **Tech.** Existing searcher, deterministic scores. **Data.** Corpus. **Complexity.** M. **Cost.** 3× retrieval, still no tokens.
**Risks.** The proxy may not correlate with true answerability.
**Success measures.** Abstention precision/recall on answerable vs unanswerable questions.
**Status.** Not implemented; designed.

---

### A08 · Corpus Health Auditor
**Problem.** Duplicate, empty, stale or mis-encoded documents quietly poison retrieval and benchmarks.
**Users.** Corpus owners, benchmark maintainers.
**Solution.** Report exact/near duplicates, language mix, chunk-length outliers, date staleness, encoding damage and empty sections, with per-file evidence.
**Difference.** Diagnoses the input instead of tuning the model.
**Value.** Trustworthy corpora and benchmarks.
**Feasibility.** High. **Tech.** Hashes, MinHash-style shingles, statistics. **Data.** Corpus. **Complexity.** S-M. **Cost.** Negligible.
**Risks.** Near-duplicate thresholds need tuning; a "stale" label needs a policy.
**Success measures.** Known injected duplicates and corruptions are all found with no false positives on the clean SciFact smoke set.
**Status.** Not implemented; designed.

---

### A09 · Answer Diffing
**Problem.** Changing a chunker, model or prompt silently changes answers; there is no regression view at the answer level.
**Users.** RAG maintainers, evaluators.
**Solution.** Ask the same question under two configurations, align answer sentences, and classify each as added, removed, retained or contradicted, with citation support on both sides.
**Difference.** Behavioural diffing for RAG, complementing numeric benchmarks.
**Value.** Catches regressions the aggregate nDCG hides.
**Feasibility.** High. **Tech.** Existing pipeline + sentence alignment. **Data.** Fixed question set. **Complexity.** M. **Cost.** Two runs per question.
**Risks.** Alignment errors on paraphrase.
**Success measures.** Detects a deliberately changed answer and reports unchanged ones as unchanged.
**Status.** Not implemented; designed.

---

### A10 · Query Decomposition & Multi-hop Retrieval
**Problem.** "Which paper introduced the method that beat X on Y?" needs several retrievals.
**Users.** Researchers, support engineers.
**Solution.** Decompose into sub-questions, retrieve for each, merge evidence with per-hop provenance, and answer only from the merged set.
**Difference.** Hop-level citations, so a multi-hop answer can be audited per hop.
**Value.** Answers questions single-pass retrieval cannot.
**Feasibility.** Medium. **Tech.** LLM decomposition + existing retrieval, or rule-based splitting. **Data.** Corpus. **Complexity.** M-L. **Cost.** One LLM call plus multiple retrievals.
**Risks.** Error compounding; decomposition quality dominates.
**Success measures.** Multi-hop QA accuracy vs single-pass on a labelled set.
**Status.** Not implemented; designed.

---

### A11 · Personalized Knowledge Workspace
**Problem.** Collections, history and preferences are global and stateless.
**Users.** Recurring users.
**Solution.** Per-user collections, saved notes, reading history and retrieval preferences with tenancy enforced at the serving layer.
**Difference.** Personal corpus scoping on top of the local-first core.
**Value.** The product remembers what the user is working on.
**Feasibility.** High. **Tech.** SQLite/Postgres, existing serving. **Data.** User-generated. **Complexity.** M. **Cost.** Negligible.
**Risks.** The grounded service has no auth today; tenancy must be designed before storage.
**Success measures.** A user can only read their own collections (authorisation tests).
**Status.** Not implemented; designed.

---

### A12 · Offline Knowledge Briefing Generator
**Problem.** Users get one answer at a time but need an orientation document for a new corpus.
**Users.** Students starting a course, engineers onboarding to docs, analysts.
**Solution.** Generate a structured briefing: main topics, representative claims per topic, detected conflicts, glossary terms, open questions and a suggested reading order, with source offsets. Deterministic extraction first; an LLM summary is optional and labelled.
**Difference.** A synthesis artifact rather than another chat box.
**Value.** Turns a pile of documents into an orientation in one run.
**Feasibility.** High. **Tech.** Existing BM25 for topic seeds, claim extraction, optional LLM. **Data.** Corpus. **Complexity.** M. **Cost.** Zero without the LLM; one call with it.
**Risks.** Topic labels from term frequency can be vague; summaries can over-claim.
**Success measures.** Coverage of seeded topics, human usefulness rating, runtime on a 50-document corpus.
**Status.** Not implemented; designed.

---

### A13 · Contradiction Timeline
**Problem.** When sources disagree, the reader does not know which is newer or whether the disagreement is temporal.
**Users.** Researchers, policy analysts.
**Solution.** Attach dates to claims and render conflicting clusters on a timeline, flagging "newer supersedes older" as a hypothesis for the reader to confirm.
**Difference.** Disagreement plus chronology, never an automatic verdict.
**Value.** Distinguishes a real conflict from an outdated source.
**Feasibility.** Medium-high. **Tech.** A02 date extraction + A01 claim graph. **Data.** Dated documents. **Complexity.** S-M. **Cost.** Negligible.
**Risks.** Missing dates; chronology is not correctness.
**Success measures.** Correct ordering on dated fixtures; conflicting pairs grouped.
**Status.** Not implemented; designed (depends on A01 + A02).

---

### A14 · RAG Playground API & SDK
**Problem.** Integrating the grounded service means reading the source; there is no typed client or streaming contract.
**Users.** Developers building on the product.
**Solution.** Publish a typed Python client (ask, evidence, health, metrics), streaming responses and citation spans, with runnable examples.
**Difference.** A documented, typed developer surface over a measured core.
**Value.** Makes the engine reusable.
**Feasibility.** High. **Tech.** HTTPX, Pydantic. **Data.** None. **Complexity.** S-M. **Cost.** Negligible.
**Risks.** API churn while the product is pre-1.0.
**Success measures.** Examples run against a local server; types match the OpenAPI schema.
**Status.** Not implemented; designed.

---

### A15 · Retrieval Ablation Lab
**Problem.** The repo has benchmark results but no way to run a controlled ablation on a user's own corpus.
**Users.** Evaluators, ML engineers.
**Solution.** One command/UI to compare BM25, dense, hybrid and RRF settings on a corpus with consistent metrics and a committed report.
**Difference.** Reproducible ablations with the protocol fixed before results.
**Value.** Evidence-driven retrieval choices.
**Feasibility.** High. **Tech.** Existing benchmarks and metrics. **Data.** Corpus + queries/qrels. **Complexity.** M. **Cost.** CPU only.
**Risks.** Small corpora give noisy differences; needs confidence intervals.
**Success measures.** Reproduces the committed SciFact ordering; reports bootstrap CIs.
**Status.** Not implemented; designed.
