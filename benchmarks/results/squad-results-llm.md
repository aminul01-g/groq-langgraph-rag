# SQuAD v2 grounded-QA evaluation

- Sample: 20 answerable + 20 unanswerable (seed 7)
- Contexts / chunks: 40 / 43
- Generator: `openai-compatible:nvidia/nemotron-3.5-lightning:free` · Embedder: `BAAI/bge-small-en-v1.5`
- Dataset SHA-256: `80a5225e94905956a6446d296ca1093975c4d3b3260f1d6c8f68bc2ab77182d8`

| Metric | Value |
|---|---:|
| Retrieval Recall@5 (gold passage) | 1.0000 |
| Answer containment (answered answerable) | 0.8947 |
| Token F1 (answered answerable) | 0.2072 |
| Exact match | 0.0000 |
| Citation gold accuracy | 0.9500 |
| Abstention on unanswerable (correct refusal) | 0.6500 |
| Abstention on answerable (over-refusal) | 0.0500 |
| Latency p50 / p95 (ms) | 8788.7 / 20095.8 |

Definitions are fixed in `docs/benchmark-protocol.md`.
Reproduce: `python -m grounded.cli benchmark squad`
