# ADR-002: Content-addressed chunk IDs with source offsets

Status: accepted (2026-12-04)

## Context

The prototype's trace keeps only a 200-character summary of retrieved content
(`backend/main.py:190`). Without chunk identities, retrieval precision/recall
cannot be computed and a citation cannot be checked against its source.

## Decision

- Each chunk gets `chunk_id = sha256(doc_id + "\x00" + text)[:16]`.
- Each chunk records the character offsets `[start, end)` of its span in the
  source document, so the cited evidence can be recovered verbatim.
- Qrels and citations reference `chunk_id`s, never row positions.

## Consequences

- Re-ingesting identical bytes yields identical identities; labels survive
  re-indexing.
- Changing chunking parameters changes identities by design, which forces the
  benchmark to be re-run rather than silently reusing stale labels.
- Citation validation can be mechanical (normalised containment), independent
  of any LLM judge.
