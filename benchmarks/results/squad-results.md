# SQuAD v2 grounded-QA evaluation

- Sample: 100 answerable + 100 unanswerable (seed 7)
- Contexts / chunks: 189 / 207
- Generator: `template-extractive-v1` · Embedder: `BAAI/bge-small-en-v1.5`
- Dataset SHA-256: `80a5225e94905956a6446d296ca1093975c4d3b3260f1d6c8f68bc2ab77182d8`

| Metric | Value |
|---|---:|
| Retrieval Recall@5 (gold passage) | 0.9800 |
| Answer containment (answered answerable) | 0.8000 |
| Token F1 (answered answerable) | 0.0509 |
| Exact match | 0.0000 |
| Citation gold accuracy | 0.3433 |
| Abstention on unanswerable (correct refusal) | 0.0000 |
| Abstention on answerable (over-refusal) | 0.0000 |
| Latency p50 / p95 (ms) | 6.5 / 7.9 |

Definitions are fixed in `docs/benchmark-protocol.md`.
Reproduce: `python -m grounded.cli benchmark squad`
