# ADR-004: Mechanical citation validation (lexical containment), not an LLM judge

Status: accepted (2026-12-04)

## Context

The flagship thesis is that every presented sentence is grounded in retrieved
evidence. Two ways to check this:

1. **LLM judge** — ask a model whether the sentence is supported. Flexible, but
   the verdict depends on a model version, is not reproducible offline, and
   would need human calibration before it could be trusted (the ≥200-label
   calibration the wider program still owes).
2. **Mechanical containment** — the sentence must carry a citation to a
   retrieved chunk, and a threshold share of its content words must literally
   occur in that chunk.

## Decision

Use (2) as the enforcement gate in the pipeline: unsupported sentences are
dropped, and if none survive the system abstains. Fail-closed by construction —
fabricated chunk IDs, missing citations, and low containment all fail.

LLM-judged faithfulness remains a *reported evaluation metric* (P3), never the
gate that decides what the user sees.

## Consequences

- Deterministic, key-free, unit-testable validation (adversarial cases in
  `tests/test_generation.py`).
- Known limitation, stated plainly: genuine paraphrases can fail containment
  and be dropped. The validator is a floor against fabrication, not a measure
  of answer quality. Tightening it (embeddings-based support scores) is future
  work and must be measured against the gold QA set before adoption.
