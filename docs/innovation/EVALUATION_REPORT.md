# Evaluation Report — Groq LangGraph RAG

## What was measured

| Check | Command | Result |
|---|---|---|
| Full test suite | `.venv/bin/python -m pytest` | **68 passed, 2 skipped** (baseline 55 passed, 2 skipped) |
| New evidence tests | `pytest tests/test_evidence.py` | **13 passed** |
| Lint | `ruff check src tests` | clean |
| Formatting | `ruff format --check` on changed files | clean after formatting |

The 2 skips are pre-existing and unrelated (they were skipped before this mission).

## Behavioural evidence (from the tests)

- **Provenance is exact:** for every extracted claim, `chunk.text[start:end] == claim.text`.
- **Agreement is detected:** near-identical positive claims are linked as `supports`.
- **Disagreement is detected:** a negated claim is linked to its positive counterpart as
  `contradicts`, and the reason mentions polarity.
- **Numeric conflict is explained:** "20 percent" vs "35 percent" is flagged with both
  values in the reason string.
- **Unrelated claims are not force-linked:** a finance sentence shares no link with the
  soil/rice claims.
- **Clustering:** related claims group, and a conflicting cluster is flagged.
- **Bounded work:** with `max_claims=2` the map keeps two claims and sets `truncated=True`.
- **Determinism:** two runs over the same document produce identical serialised maps.
- **Empty retrieval** returns an empty map rather than an error.
- **HTTP contract:** `POST /evidence` returns a request id, at least one claim, clusters
  and links for a small corpus.

## What was NOT measured

- **No contradiction benchmark.** There is no labelled contradiction dataset in the
  repository, so precision/recall of `contradicts` links is unknown. The tests verify
  mechanism, not accuracy on real scientific text. This is the main validity gap.
- **No latency benchmark.** The map is O(n²) over claims; with the 200-claim cap the
  worst case is ~20k comparisons, but no timing was recorded on a large corpus.
- **No user study.** Usefulness is argued from the design, not demonstrated with users.
- **No LLM comparison.** Whether an LLM would find paraphrased contradictions better
  than this lexical method was not tested.

## Honest assessment

The feature is real, deterministic and provenance-safe. It is a *candidate generator*
for disagreement, not an entailment engine: a pair labelled `contradicts` deserves a
human read, and paraphrased disagreement without shared vocabulary will be missed. The
next evaluation step is a hand-labelled set of 50 claim pairs to measure precision and
recall before any accuracy claim is made.
