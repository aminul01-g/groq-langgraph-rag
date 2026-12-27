"""Ablation runner: single-shot pipeline vs bounded agentic retrieval.

Arms (one variable at a time, same corpus, same generator, same top_k):

    A. shipped            single-shot hybrid retrieval (the production path)
    B. +plan              agentic controller, query plan on, no gate
    C. +plan+gate         plan + sufficiency gate (re-retrieve when coverage is low)
    D. +plan+gate+abstain full controller (abstains when coverage stays low)

Reports per arm: answered rate on answerable questions, correct abstention on
unanswerable questions, citation support, token F1, retrieval rounds, latency
p50/p95, and a paired bootstrap difference vs arm A with a 95% interval. A win
is only claimed when the paired interval excludes zero.

Usage:
    python scripts/run_ablation.py                 # full dataset, fastembed
    python scripts/run_ablation.py --embedder hashing --limit 10
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from grounded.agentic import ControllerConfig, build_agentic, make_prf_planner  # noqa: E402
from grounded.chunking import chunk_document  # noqa: E402
from grounded.embeddings import FastEmbedEmbedder, HashingEmbedder  # noqa: E402
from grounded.evaluation import load_dataset, token_f1  # noqa: E402
from grounded.generation import TemplateGenerator  # noqa: E402
from grounded.pipeline import GroundedPipeline, PipelineConfig, build_searcher  # noqa: E402

ARMS = {
    "A_shipped": ControllerConfig(plan_queries=False),
    "B_plan": ControllerConfig(plan_queries=True),
    "C_plan_gate": ControllerConfig(plan_queries=True, sufficiency_gate=True),
    "D_full": ControllerConfig(
        plan_queries=True, sufficiency_gate=True, abstain_on_insufficient=True
    ),
    # E uses a feedback planner, so it needs its own search closure (built in main).
    "E_prf": ControllerConfig(
        plan_queries=True, sufficiency_gate=True, abstain_on_insufficient=True
    ),
    # F forces the feedback round (no early exit) — the actual information-gain test.
    "F_prf_nogate": ControllerConfig(
        plan_queries=True, sufficiency_gate=False, abstain_on_insufficient=False
    ),
}


def pct(values: list[float]) -> float:
    return round(100.0 * statistics.mean(values), 2) if values else 0.0


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(p * len(ordered)))
    return round(ordered[idx], 2)


def paired_bootstrap(a: list[float], b: list[float], *, n_boot: int = 2000, seed: int = 42) -> dict:
    """Paired bootstrap of mean(b) - mean(a) over the same questions."""
    import numpy as np

    if len(a) != len(b) or not a:
        return {"delta": None, "ci95": None, "n": 0}
    rng = np.random.default_rng(seed)
    arr_a = np.asarray(a, dtype=float)
    arr_b = np.asarray(b, dtype=float)
    idx = rng.integers(0, len(arr_a), size=(n_boot, len(arr_a)))
    deltas = (arr_b[idx] - arr_a[idx]).mean(axis=1)
    low, high = np.quantile(deltas, [0.025, 0.975])
    return {
        "delta": round(float((arr_b - arr_a).mean()), 4),
        "ci95": [round(float(low), 4), round(float(high), 4)],
        "n": len(a),
    }


def run_arm(pipeline, cases, *, name: str) -> dict:
    rows = []
    for case in cases:
        trace = pipeline.ask(case.question)
        answer = trace.answer
        text = (answer.text if answer else "") or ""
        abstained = bool(answer.abstained) if answer else True
        citations = list(getattr(answer, "citations", []) or []) if answer else []
        supported = sum(1 for c in citations if c.supported)
        controller = (trace.meta or {}).get("controller") or {}
        coverages = controller.get("coverage_scores") or []
        rows.append(
            {
                "question": case.question,
                "answerable": case.answerable,
                "abstained": abstained,
                "route": trace.route,
                "f1": token_f1(text, case.reference_answer)
                if (case.answerable and case.reference_answer)
                else 0.0,
                "answered_answerable": 1.0 if (case.answerable and not abstained) else 0.0,
                "abstained_unanswerable": 1.0 if ((not case.answerable) and abstained) else 0.0,
                "citation_support": (supported / len(citations)) if citations else 0.0,
                "rounds": controller.get("rounds", 0) or 0,
                "coverage": coverages[-1] if coverages else None,
                "decision": controller.get("decision", "answer"),
                "queries": controller.get("queries") or [],
            }
        )
    return {"name": name, "rows": rows}


def diagnostics(arm: dict) -> dict:
    """Explain *why* an arm did or did not differ from the shipped path.

    A null ablation is only informative if you can show the mechanism was
    exercised: how often the plan produced a second query, how often the gate
    re-retrieved, and where coverage sat relative to the threshold.
    """
    rows = arm["rows"]
    with_controller = [r for r in rows if r["queries"]]
    gate_extra = [r for r in with_controller if (r["rounds"] or 0) > 1]
    coverages = [r["coverage"] for r in with_controller if r["coverage"] is not None]
    unanswerable = [r for r in rows if not r["answerable"]]
    answerable = [r for r in rows if r["answerable"]]
    return {
        "questions_with_controller": len(with_controller),
        "plan_produced_second_query": sum(1 for r in with_controller if len(r["queries"]) > 1),
        "gate_triggered_extra_round": len(gate_extra),
        "coverage_mean": round(statistics.mean(coverages), 4) if coverages else None,
        "coverage_min": round(min(coverages), 4) if coverages else None,
        "coverage_max": round(max(coverages), 4) if coverages else None,
        "coverage_at_or_above_threshold": sum(1 for c in coverages if c >= 0.5),
        "abstain_insufficient": sum(1 for r in rows if r["decision"] == "abstain_insufficient"),
        "answerable_abstained": sum(1 for r in answerable if r["abstained"]),
        "unanswerable_abstained": sum(1 for r in unanswerable if r["abstained"]),
    }


def summarize(arm: dict) -> dict:
    rows = arm["rows"]
    return {
        "n": len(rows),
        "answered_rate_answerable": pct(
            [r["answered_answerable"] for r in rows if r["answerable"]]
        ),
        "abstention_rate_unanswerable": pct(
            [r["abstained_unanswerable"] for r in rows if not r["answerable"]]
        ),
        "citation_support_rate": pct(
            [r["citation_support"] for r in rows if r["citation_support"] > 0]
        ),
        "mean_token_f1": round(statistics.mean([r["f1"] for r in rows if r["answerable"]]), 4)
        if any(r["answerable"] for r in rows)
        else 0.0,
        "mean_rounds": round(statistics.mean([r["rounds"] for r in rows]), 2),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="run_ablation", description=__doc__)
    parser.add_argument("--corpus", type=Path, default=REPO / "eval" / "corpus")
    parser.add_argument("--dataset", type=Path, default=REPO / "eval" / "labelled_dataset.jsonl")
    parser.add_argument("--embedder", choices=["fastembed", "hashing"], default="fastembed")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--out", type=Path, default=REPO / "benchmarks" / "results" / "agentic-ablation.json"
    )
    args = parser.parse_args(argv)

    chunks = []
    for path in sorted(args.corpus.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".txt"}:
            chunks.extend(chunk_document(path.stem, path.read_text(encoding="utf-8")))
    if not chunks:
        print(f"no documents under {args.corpus}", file=sys.stderr)
        return 2

    embedder = HashingEmbedder() if args.embedder == "hashing" else FastEmbedEmbedder()
    generator = TemplateGenerator()
    cases = load_dataset(args.dataset)
    if args.limit:
        cases = cases[: args.limit]

    base = GroundedPipeline(
        build_searcher(chunks, embedder), generator, PipelineConfig(top_k=args.top_k)
    )

    results = {}
    for name, config in ARMS.items():
        if name == "A_shipped":
            pipeline = base
        elif name in ("E_prf", "F_prf_nogate"):
            # Feedback planner: round 2's query depends on round 1's evidence.
            probe = build_agentic(
                chunks, embedder, generator=generator, base_pipeline=base, config=config
            )
            probe.planner = make_prf_planner(probe._search)
            pipeline = probe
        else:
            pipeline = build_agentic(
                chunks, embedder, generator=generator, base_pipeline=base, config=config
            )
        results[name] = run_arm(pipeline, cases, name=name)
        print(f"{name}: {summarize(results[name])}")

    # Paired comparisons against the shipped arm, on per-question metrics.
    base_rows = results["A_shipped"]["rows"]
    comparisons = {}
    for name, arm in results.items():
        if name == "A_shipped":
            continue
        for metric in ("f1", "answered_answerable", "abstained_unanswerable", "citation_support"):
            comparisons[f"{name}__{metric}"] = paired_bootstrap(
                [r[metric] for r in base_rows], [r[metric] for r in arm["rows"]]
            )

    payload = {
        "run_at": datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ"),
        "corpus": str(args.corpus.relative_to(REPO)),
        "dataset": str(args.dataset.relative_to(REPO)),
        "embedder": getattr(embedder, "name", args.embedder),
        "generator": generator.name,
        "top_k": args.top_k,
        "n": len(cases),
        "arms": {name: summarize(arm) for name, arm in results.items()},
        "diagnostics": {name: diagnostics(arm) for name, arm in results.items()},
        "paired_vs_shipped": comparisons,
        "note": (
            "Deterministic controller (lexical planner + coverage gate); no model calls in the "
            "retrieval policy. Self-authored 55-question labelled set: a demo/refusal dataset, "
            "not a headline retrieval benchmark. Paired bootstrap, 2000 resamples, seed 42."
        ),
        "per_question": {name: arm["rows"] for name, arm in results.items()},
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"\nwritten: {args.out.relative_to(REPO)}")
    for key, cmp in comparisons.items():
        if "f1" in key or "abstained_unanswerable" in key:
            print(f"  {key}: delta={cmp['delta']} ci95={cmp['ci95']} n={cmp['n']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
