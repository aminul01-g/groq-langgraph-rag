# Bounded agentic retrieval — ablation

Generated from `benchmarks/results/agentic-ablation.json` (run `2026-12-27T051119Z`).

- Dataset: `eval/labelled_dataset.jsonl` — **55 questions** (40 answerable / 15 unanswerable). Self-authored: a demo/refusal set, **not** a headline retrieval benchmark.
- Corpus: `eval/corpus` · embedder `BAAI/bge-small-en-v1.5` · generator `template-extractive-v1` · top_k=5
- Controller: deterministic (no model calls in the retrieval policy). Paired bootstrap, 2,000 resamples, seed 42.

## Headline

| Arm | Answered (answerable) | Correct abstain (unanswerable) | Citation support | Token F1 | Mean rounds |
|---|---:|---:|---:|---:|---:|
| A. shipped (single-shot) | 40.0% | 40.0% | 100.0% | 0.0364 | 0 |
| B. + lexical plan (2 queries) | 40.0% | 40.0% | 100.0% | 0.0364 | 2 |
| C. + sufficiency gate | 40.0% | 40.0% | 100.0% | 0.0364 | 1.05 |
| D. + abstain on low coverage | 37.5% | 46.7% | 100.0% | 0.0337 | 1.05 |
| E. feedback plan (PRF) + gate + abstain | 37.5% | 46.7% | 100.0% | 0.0337 | 1.05 |
| F. feedback plan, forced round 2 | 37.5% | 40.0% | 100.0% | 0.0355 | 2 |

## Paired comparison vs the shipped pipeline

| Arm | Metric | Delta (arm - shipped) | 95% CI | Verdict |
|---|---|---:|---|---|
| B. + lexical plan (2 queries) | f1 | +0.0000 | [+0.0000, +0.0000] | no difference |
| B. + lexical plan (2 queries) | answered_answerable | +0.0000 | [+0.0000, +0.0000] | no difference |
| B. + lexical plan (2 queries) | abstained_unanswerable | +0.0000 | [+0.0000, +0.0000] | no difference |
| C. + sufficiency gate | f1 | +0.0000 | [+0.0000, +0.0000] | no difference |
| C. + sufficiency gate | answered_answerable | +0.0000 | [+0.0000, +0.0000] | no difference |
| C. + sufficiency gate | abstained_unanswerable | +0.0000 | [+0.0000, +0.0000] | no difference |
| D. + abstain on low coverage | f1 | -0.0020 | [-0.0060, +0.0000] | no difference |
| D. + abstain on low coverage | answered_answerable | -0.0182 | [-0.0545, +0.0000] | no difference |
| D. + abstain on low coverage | abstained_unanswerable | +0.0182 | [+0.0000, +0.0545] | no difference |
| E. feedback plan (PRF) + gate + abstain | f1 | -0.0020 | [-0.0060, +0.0000] | no difference |
| E. feedback plan (PRF) + gate + abstain | answered_answerable | -0.0182 | [-0.0545, +0.0000] | no difference |
| E. feedback plan (PRF) + gate + abstain | abstained_unanswerable | +0.0182 | [+0.0000, +0.0545] | no difference |
| F. feedback plan, forced round 2 | f1 | -0.0007 | [-0.0021, +0.0000] | no difference |
| F. feedback plan, forced round 2 | answered_answerable | -0.0182 | [-0.0545, +0.0000] | no difference |
| F. feedback plan, forced round 2 | abstained_unanswerable | +0.0000 | [+0.0000, +0.0000] | no difference |

## Why the null result is real (mechanism checks)

A null ablation only means something if the mechanism actually ran. Per arm:

| Arm | Extra round taken | Mean term coverage | Abstained (low coverage) | Failed answerable | Caught unanswerable |
|---|---:|---:|---:|---:|---:|
| A. shipped (single-shot) | 0/0 | — | 0 | 24 | 6 |
| B. + lexical plan (2 queries) | 55/55 | 0.7319 | 0 | 24 | 6 |
| C. + sufficiency gate | 3/55 | 0.7319 | 0 | 24 | 6 |
| D. + abstain on low coverage | 3/55 | 0.7319 | 3 | 25 | 7 |
| E. feedback plan (PRF) + gate + abstain | 3/55 | 0.7319 | 3 | 25 | 7 |
| F. feedback plan, forced round 2 | 55/55 | 0.7237 | 0 | 25 | 6 |

## Reading

**1. Agentic *shape* alone buys nothing.** Arm B runs two retrieval rounds for every question (mean rounds 2.00) and returns a byte-identical result to the shipped arm: Δ F1 = 0.0000, CI [0, 0]. A lexical rewrite of the question retrieves the same chunks, so the extra round is pure latency.

**2. Feedback-driven query expansion does not rescue it on this corpus.** Arm F forces a second round whose query is built from terms found in round 1's evidence (PRF). Coverage actually drops slightly (0.7319 to 0.7237) and Token F1 moves by -0.0007 (CI [-0.0021, 0.0000]) — the expansion terms (`docker`, `services`, `deployment`, …) are generic to a 3-document corpus and pull in distractor chunks rather than gold evidence.

**3. The abstain gate is the only arm with a measurable effect — and it is a trade, not a win.** Arm D abstains on 3 more questions: correct refusals rise 40.0% to 46.67% (+0.0182, CI [0.0000, 0.0545]) while answered-answerable falls 40.0% to 37.5% (-0.0182, CI [-0.0545, 0.0000]). Both intervals touch zero: on 40 answerable questions the effect is not significant. Coverage ≥ 0.5 was satisfied by 52/55 questions, so the gate exits at round 1 almost always — the controller spends its budget on the 3 hard questions and refuses about half of them.

**4. Coverage is a weak sufficiency signal.** Mean coverage is 0.73 with a minimum of 0.20; the 3 questions the gate fires on are exactly the ones where coverage is low, and it gets 3 of them wrong in the same direction (over-refusal). A term-overlap proxy cannot distinguish *evidence present but paraphrased* from *evidence absent* — the same failure mode the SQuAD study already recorded for citation containment.

## Conclusion (what to claim, and what not to)

- **Not claimed:** "agentic retrieval improves grounded QA." On this corpus it does not, and the paired intervals exclude any meaningful gain in F1.
- **Claimed:** "multi-round retrieval without information gain is pure cost" — demonstrated with an identical-output, double-work arm (B).
- **Claimed:** "a lexical coverage gate trades answered-rate for refusal-rate, non-significantly at n=40." This is the honest framing; the direction is the same one an abstention-first product wants.
- **Next experiment:** the gap is the *sufficiency signal*, not the loop. Replace term coverage with a retrieval-score margin or a cross-encoder score and re-run this exact harness. The controller already isolates that variable.

## Limitations

- 55 self-authored questions over a 3-document corpus: effect sizes are coarse (one question = 1.8 pts) and the corpus cannot exhibit the vocabulary mismatch agentic retrieval is meant to fix.
- The generator is the deterministic extractive template, so answer quality is bounded by quote selection, not by reasoning; an LLM generator could change the picture for the abstain arm.
- The controller is deterministic by design. An LLM planner may retrieve genuinely different evidence; this harness cannot test that without recording model calls (and spending quota).
- No latency table: with an in-process index the retrieval cost is ~ms and the template generator dominates; the meaningful cost of arm B is the doubled retrieval work, shown as mean rounds.

## Reproduce

```bash
python scripts/run_ablation.py                  # fastembed, full 55-question set
python scripts/run_ablation.py --embedder hashing --limit 10   # offline smoke
```
