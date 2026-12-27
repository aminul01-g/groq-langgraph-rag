# Evaluation dashboard

Generated `2026-12-24 14:57 UTC` by `scripts/build_dashboard.py` from `var/eval_runs/` (1 run(s)) and `var/traces/` (110 span(s)).
All values are measured; missing inputs are shown as `—`.

## Grounded evaluation runs

| Run | Embedder | Generator | n | Answered (answerable) | Abstained (unanswerable) | Citation support | Token F1 | Latency p50 / p95 |
|---|---|---|---|---|---|---|---|---|
| `2026-12-24T145259Z-fastembed-template.json` | BAAI/bge-small-en-v1.5 | template-extractive-v1 | 55 | 40.0% | 40.0% | 100.0% | 0.036 | 5.24 / 6.22 ms |

## Live trace spans

- Spans: **110** (2026-12-24T14:45:57.764+00:00 → 2026-12-24T14:52:59.739+00:00)
- Routes: `abstain`=60, `retrieve`=50
- Services: `grounded`=110
- Abstain rate: **54.5%**
- Citation support rate: **100.0%**
- Latency p50/p95/max: **5.5 / 6.5 / 7.07 ms**
- Tokens: **0**, cost: **$0.000000**
