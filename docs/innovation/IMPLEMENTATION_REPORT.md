# Implementation Report — Groq LangGraph RAG

## Implemented innovation

**A01 · Evidence Map & Contradiction Detection.** A deterministic claim-level
analysis layer over the existing retrieval core, available as a library, a CLI
command and an HTTP endpoint.

## Files changed

| File | Change |
|---|---|
| `src/grounded/evidence.py` | **New.** Claim extraction with exact offsets, polarity/numbers/years, pairwise relation classification, union-find clustering, `EvidenceMap` serialisation. |
| `src/grounded/pipeline.py` | Extracted `GroundedPipeline.retrieve()` from `ask()` so evidence and answering share one retrieval path (behaviour-preserving). |
| `src/grounded/serving.py` | Added typed evidence contracts and `POST /evidence` with the same limiter/readiness/timeout guards as `/ask`. |
| `src/grounded/cli.py` | Added `grounded evidence "question" --corpus … [--json] [--top-k]`. |
| `tests/test_evidence.py` | **New.** 13 tests. |
| `docs/innovation/*` | Mission documentation. |

No existing retrieval, generation or benchmark code was modified semantically; the
`retrieve()` extraction is a refactor covered by the existing pipeline tests.

## How it works

1. Retrieved chunks are split into sentences with a boundary scan that preserves
   character offsets (never re-normalised text).
2. Fragments with fewer than four content tokens are dropped.
3. Each claim records polarity (odd negation count → −1), numeric values, years and
   the set of content tokens.
4. Every pair is scored by Jaccard overlap. Pairs sharing fewer than two tokens or
   below 0.20 are unrelated. Opposite polarity → `contradicts`; same polarity with
   different numbers → `contradicts`; overlap ≥ 0.45 → `supports`; otherwise `related`.
5. Union-find groups linked claims into clusters labelled by their most common terms.

## Configuration

None. No API keys, model downloads or new dependencies are required.

## Usage

```bash
grounded evidence "does sleep improve memory consolidation" --corpus eval/corpus --embedder hashing
grounded evidence "does sleep improve memory consolidation" --corpus eval/corpus --json
```

```python
from grounded.evidence import build_evidence_map
evidence = build_evidence_map(question, pipeline.retrieve(question, 8))
```

## What is demonstrably real

- Claim spans are exact substrings of their source chunks (asserted in tests).
- Relations and clusters are computed by documented rules, not generated text.
- The endpoint is wired and exercised through FastAPI's test client.
- The full suite passes: **68 passed, 2 skipped**; `ruff check src tests` clean.

## Not implemented

A03, A12, A13, A07 and A04 are designed in `INNOVATION_ARCHITECTURE.md` but have no
code. No LLM synthesis of the evidence map was added: it would be unmeasurable in
this environment and would blur the deterministic guarantee.
