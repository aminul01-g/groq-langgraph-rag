# ADR-001: Local-first embeddings and an exact dense index

Status: accepted (2026-12-04)

## Context

The prototype requires Pinecone for vectors and Groq for generation. That makes
retrieval numbers depend on a hosted index, three API keys, and a model the
provider can retire (this already happened once: `llama-3.3-70b-versatile` →
`openai/gpt-oss-120b`). A benchmark that cannot be re-run by a reviewer is not
evidence.

## Decision

- Embeddings run locally with `BAAI/bge-small-en-v1.5` via fastembed (ONNX,
  384-dim). No API key, no network dependency at inference time.
- Dense search is exact cosine over a normalised NumPy matrix. At the corpus
  sizes this project targets, exact search is fast enough and removes
  approximate-recall confounds from the benchmark.
- Generation providers sit behind a protocol; the evaluation harness records
  the exact model and version for every run.

## Consequences

- Reproducible retrieval metrics from a clean clone with one command.
- CPU-only demo deployment is viable (important for the public demo).
- Trade-off accepted: an ANN backend (e.g. HNSW) becomes a later optimisation
  behind the same interface if corpus sizes grow; exact search is correct but
  O(n) per query.
