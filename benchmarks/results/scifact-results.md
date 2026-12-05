# BEIR SciFact — retrieval baseline

- Documents: 5,183
- Queries evaluated: 300
- Embedder: `BAAI/bge-small-en-v1.5`
- Index build: 873090 ms

| Method | nDCG@10 | 95% CI | Recall@100 | MRR@10 | p50 ms | p95 ms |
|---|---:|---|---:|---:|---:|---:|
| bm25 | 0.6481 | [0.603, 0.694] | 0.8659 | 0.6131 | 2.62 | 8.19 |
| dense | 0.7215 | [0.679, 0.765] | 0.9550 | 0.6891 | 3.61 | 8.02 |
| hybrid | 0.7029 | [0.658, 0.748] | 0.9650 | 0.6736 | 6.80 | 13.36 |

Reproduce:

```bash
python -m grounded.cli benchmark scifact --embedder fastembed
```

SciFact is a public BEIR benchmark; the qrels are external and were not
authored by this project.
