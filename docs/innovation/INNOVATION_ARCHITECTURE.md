# Innovation Architecture — Groq LangGraph RAG

Design for the six selected ideas. **Only A01 is implemented**; the others are designs,
clearly marked. No design below claims working code.

## A01 · Evidence Map & Contradiction Detection (implemented)

### Feature requirements
- FR1: each retained claim must map to an exact source span (`chunk_id`, `start`, `end`) such that `chunk.text[start:end] == claim.text`.
- FR2: claims carry polarity (+1/−1), numeric values and year mentions.
- FR3: every claim pair is classified as `supports`, `contradicts` or `related`, with human-readable reasons; unrelated pairs produce no link.
- FR4: overlapping claims are grouped into clusters; a cluster reports whether it contains a conflict.
- FR5: claim count is bounded (default 200) and truncation is reported.
- FR6: the map is exposed via the library, the CLI and `POST /evidence`.
- FR7: no LLM is required; output is deterministic for identical input.

### User stories
- As a researcher, I want to see which retrieved passages disagree so I do not average them into a false consensus.
- As an analyst, I want to jump from a claim to its exact source span to verify it myself.
- As a developer, I want to consume the map as JSON so I can build my own review UI.

### Workflow
1. `pipeline.retrieve(question, top_k)` returns hits.
2. `claims_from_chunk` splits each chunk into offset-preserving sentences, drops fragments, extracts features.
3. Pairwise comparison yields links.
4. Union-find clusters the links.
5. The CLI renders a human summary or `--json`; `/evidence` returns the typed map.

### System architecture
- `src/grounded/evidence.py` — pure logic (`Claim`, `ClaimLink`, `EvidenceCluster`, `EvidenceMap`, `build_evidence_map`).
- `src/grounded/pipeline.py` — new `GroundedPipeline.retrieve()` extracted from `ask()` so evidence and answering share one retrieval path.
- `src/grounded/serving.py` — `EvidenceRequest`/`EvidenceResponse` models and `POST /evidence` with the same rate limiting, readiness and timeout guards as `/ask`.
- `src/grounded/cli.py` — `grounded evidence "question" --corpus … [--json]`.

### Database changes
None. The map is computed per request from retrieved chunks.

### API changes
`POST /evidence` → `{request_id, query, claims[], links[], clusters[], stats, truncated}`.
Claims expose `docId`, `chunkId`, `start`, `end`, `polarity`, `numbers`; links expose `left`, `right`, `relation`, `overlap`, `reasons`.

### Frontend changes
None in this mission. The demo page can later render clusters as a two-column debate view.

### AI/ML components
Classical NLP only: sentence segmentation, negation-based polarity, numeric extraction, Jaccard similarity, union-find clustering. An LLM summariser is deliberately excluded so the output stays auditable.

### External dependencies
None beyond the existing runtime.

### Security requirements
- Inputs are the user's question (≤2000 chars) and `top_k` (1–20); no paths or code execution.
- Same rate limiter and readiness gate as `/ask`.
- Claims quote corpus text only; no generated content is attributed to a source.

### Testing strategy
Unit tests cover offset exactness, short-sentence rejection, support/contradiction/numeric-conflict links, unrelated isolation, clustering, stats, empty retrieval, truncation, determinism, and the HTTP endpoint.

### Acceptance criteria
- Every claim span verifies against its chunk.
- A negated sentence is linked to its positive counterpart as `contradicts`.
- Two sentences with different values for the same measure are flagged with both values.
- Repeated runs are byte-identical.

### Failure scenarios
| Scenario | Behaviour |
|---|---|
| No hits | Empty map with zero stats |
| Malformed/oversized chunk text | Sentences still split; no crash |
| Very large retrieval | Claims capped, `truncated=true` |
| Pipeline timeout | `504` from the existing handler |
| Corpus not ready | `503` |

---

## A03 · Citation Verification Studio (designed, not implemented)
- **Goal:** inspect every generated sentence against its source span and adjudicate.
- **Backend:** persist `SentenceCitation` spans in the trace; endpoints to accept/reject a sentence and request a re-answer using only accepted evidence.
- **Frontend:** split view (answer left, highlighted source right), keyboard adjudication, export of accepted evidence.
- **Risk:** containment is not entailment; the UI must say "lexically supported", never "true".
- **Acceptance:** no fabricated span can be displayed; rejected sentences disappear from the accepted answer.

## A12 · Knowledge Briefing Generator (designed, not implemented)
- **Goal:** one document that orients a reader in a new corpus.
- **Pipeline:** topic seeds from BM25 term clusters → representative claims per topic → conflicts from A01 → glossary by frequency and definition patterns → reading order by centrality. Optional LLM prose layer, labelled `generated`.
- **Output:** Markdown/JSON with source offsets; CLI `grounded briefing`.
- **Acceptance:** every statement is backed by at least one offset; runtime under 30 s for 50 documents with the hashing embedder.

## A13 · Contradiction Timeline (designed, not implemented)
- **Goal:** place conflicting claims on a dated axis and flag possible supersession.
- **Design:** reuse A01 links; parse dates from front-matter/filenames/content; group by cluster; render oldest → newest; label a newer-vs-older conflict as "possible supersession", never "resolved".
- **Failure:** undated claims go to an "undated" lane rather than being assigned a date.
- **Acceptance:** on a fixture with three revisions, ordering is correct and the newest is flagged.

## A07 · Self-Evaluating Retrieval (designed, not implemented)
- **Goal:** know when retrieval is insufficient.
- **Signals:** paraphrase stability (overlap of hits for three perturbations), query-term coverage, score margin between rank k and k+1.
- **Action:** `answer | expand | abstain`, recorded in the trace with the signals that drove the decision.
- **Risk:** proxies are not calibrated; evaluation must measure abstention precision/recall, not just vibes.
- **Acceptance:** on answerable/unanswerable pairs, abstention precision > 0.8 at documented recall.

## A04 · Knowledge Graph Explorer (designed, not implemented)
- **Goal:** relationship discovery across documents.
- **Design:** typed pattern extraction (X uses Y, X improves Y, X is limited by Y) + co-occurrence; nodes are normalised noun phrases; edges carry chunk provenance; query API returns k-shortest paths with sources.
- **Risk:** noisy extraction; every edge must show its evidence sentence.
- **Acceptance:** on a seeded corpus, ≥70% of extracted edges are judged valid by a human sample of 50.

## Cross-cutting decisions
- Deterministic first, LLM optional and labelled.
- Every new capability must reuse `retrieve()` and the trace, not duplicate retrieval.
- Any new endpoint inherits the rate limit, readiness gate and timeout of `/ask`.
