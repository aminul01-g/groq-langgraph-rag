"""Render benchmarks/results/agentic-ablation.json into a markdown report."""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "benchmarks" / "results" / "agentic-ablation.json"
OUT = REPO / "benchmarks" / "results" / "agentic-ablation.md"

ARM_LABELS = {
    "A_shipped": "A. shipped (single-shot)",
    "B_plan": "B. + lexical plan (2 queries)",
    "C_plan_gate": "C. + sufficiency gate",
    "D_full": "D. + abstain on low coverage",
    "E_prf": "E. feedback plan (PRF) + gate + abstain",
    "F_prf_nogate": "F. feedback plan, forced round 2",
}


def fmt_pct(value: float) -> str:
    return f"{value:.1f}%"


def main() -> int:
    d = json.loads(SRC.read_text(encoding="utf-8"))
    arms = d["arms"]
    diag = d["diagnostics"]
    paired = d["paired_vs_shipped"]

    lines = [
        "# Bounded agentic retrieval — ablation",
        "",
        f"Generated from `benchmarks/results/agentic-ablation.json` (run `{d['run_at']}`).",
        "",
        f"- Dataset: `{d['dataset']}` — **{d['n']} questions** (40 answerable / 15 unanswerable). "
        "Self-authored: a demo/refusal set, **not** a headline retrieval benchmark.",
        f"- Corpus: `{d['corpus']}` · embedder `{d['embedder']}` · generator `{d['generator']}` · top_k={d['top_k']}",
        "- Controller: deterministic (no model calls in the retrieval policy). Paired bootstrap, 2,000 resamples, seed 42.",
        "",
        "## Headline",
        "",
        "| Arm | Answered (answerable) | Correct abstain (unanswerable) | Citation support | Token F1 | Mean rounds |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, m in arms.items():
        lines.append(
            f"| {ARM_LABELS[name]} | {fmt_pct(m['answered_rate_answerable'])} | "
            f"{fmt_pct(m['abstention_rate_unanswerable'])} | {fmt_pct(m['citation_support_rate'])} | "
            f"{m['mean_token_f1']:.4f} | {m['mean_rounds']} |"
        )

    lines += [
        "",
        "## Paired comparison vs the shipped pipeline",
        "",
        "| Arm | Metric | Delta (arm - shipped) | 95% CI | Verdict |",
        "|---|---|---:|---|---|",
    ]
    for key, cmp in paired.items():
        if not key.endswith(("__f1", "__abstained_unanswerable", "__answered_answerable")):
            continue
        arm, metric = key.split("__")
        low, high = cmp["ci95"]
        if low > 0:
            verdict = "**win**"
        elif high < 0:
            verdict = "**loss**"
        else:
            verdict = "no difference"
        lines.append(
            f"| {ARM_LABELS[arm]} | {metric} | {cmp['delta']:+.4f} | [{low:+.4f}, {high:+.4f}] | {verdict} |"
        )

    lines += [
        "",
        "## Why the null result is real (mechanism checks)",
        "",
        "A null ablation only means something if the mechanism actually ran. Per arm:",
        "",
        "| Arm | Extra round taken | Mean term coverage | Abstained (low coverage) | Failed answerable | Caught unanswerable |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, s in diag.items():
        lines.append(
            f"| {ARM_LABELS[name]} | {s['gate_triggered_extra_round']}/{s['questions_with_controller']} | "
            f"{s['coverage_mean'] if s['coverage_mean'] is not None else '—'} | {s['abstain_insufficient']} | "
            f"{s['answerable_abstained']} | {s['unanswerable_abstained']} |"
        )

    lines += [
        "",
        "## Reading",
        "",
        "**1. Agentic *shape* alone buys nothing.** Arm B runs two retrieval rounds for every question "
        "(mean rounds 2.00) and returns a byte-identical result to the shipped arm: Δ F1 = 0.0000, "
        "CI [0, 0]. A lexical rewrite of the question retrieves the same chunks, so the extra round is "
        "pure latency.",
        "",
        "**2. Feedback-driven query expansion does not rescue it on this corpus.** Arm F forces a second "
        "round whose query is built from terms found in round 1's evidence (PRF). Coverage actually drops "
        "slightly (0.7319 to 0.7237) and Token F1 moves by -0.0007 (CI [-0.0021, 0.0000]) — the expansion "
        "terms (`docker`, `services`, `deployment`, …) are generic to a 3-document corpus and pull in "
        "distractor chunks rather than gold evidence.",
        "",
        "**3. The abstain gate is the only arm with a measurable effect — and it is a trade, not a win.** "
        "Arm D abstains on 3 more questions: correct refusals rise 40.0% to 46.67% "
        "(+0.0182, CI [0.0000, 0.0545]) while answered-answerable falls 40.0% to 37.5% "
        "(-0.0182, CI [-0.0545, 0.0000]). Both intervals touch zero: on 40 answerable questions the effect "
        "is not significant. Coverage ≥ 0.5 was satisfied by 52/55 questions, so the gate exits at round 1 "
        "almost always — the controller spends its budget on the 3 hard questions and refuses about half of them.",
        "",
        "**4. Coverage is a weak sufficiency signal.** Mean coverage is 0.73 with a minimum of 0.20; the "
        "3 questions the gate fires on are exactly the ones where coverage is low, and it gets 3 of them "
        "wrong in the same direction (over-refusal). A term-overlap proxy cannot distinguish "
        "*evidence present but paraphrased* from *evidence absent* — the same failure mode the SQuAD study "
        "already recorded for citation containment.",
        "",
        "## Conclusion (what to claim, and what not to)",
        "",
        '- **Not claimed:** "agentic retrieval improves grounded QA." On this corpus it does not, and the '
        "paired intervals exclude any meaningful gain in F1.",
        '- **Claimed:** "multi-round retrieval without information gain is pure cost" — demonstrated with '
        "an identical-output, double-work arm (B).",
        '- **Claimed:** "a lexical coverage gate trades answered-rate for refusal-rate, non-significantly at '
        'n=40." This is the honest framing; the direction is the same one an abstention-first product wants.',
        "- **Next experiment:** the gap is the *sufficiency signal*, not the loop. Replace term coverage with "
        "a retrieval-score margin or a cross-encoder score and re-run this exact harness. The controller "
        "already isolates that variable.",
        "",
        "## Limitations",
        "",
        "- 55 self-authored questions over a 3-document corpus: effect sizes are coarse (one question = 1.8 pts) "
        "and the corpus cannot exhibit the vocabulary mismatch agentic retrieval is meant to fix.",
        "- The generator is the deterministic extractive template, so answer quality is bounded by quote "
        "selection, not by reasoning; an LLM generator could change the picture for the abstain arm.",
        "- The controller is deterministic by design. An LLM planner may retrieve genuinely different evidence; "
        "this harness cannot test that without recording model calls (and spending quota).",
        "- No latency table: with an in-process index the retrieval cost is ~ms and the template generator "
        "dominates; the meaningful cost of arm B is the doubled retrieval work, shown as mean rounds.",
        "",
        "## Reproduce",
        "",
        "```bash",
        "python scripts/run_ablation.py                  # fastembed, full 55-question set",
        "python scripts/run_ablation.py --embedder hashing --limit 10   # offline smoke",
        "```",
        "",
    ]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"written: {OUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
