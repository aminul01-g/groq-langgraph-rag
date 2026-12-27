#!/usr/bin/env python3
"""Run the in-process grounded evaluation and record a dashboard-ready artifact.

    python scripts/run_eval.py                        # fastembed + template, full dataset
    python scripts/run_eval.py --embedder hashing --limit 10
    python scripts/run_eval.py --generator llm        # needs LLM_* env vars

Writes var/eval_runs/<date>-<embedder>-<generator>.json and appends spans to
var/traces/. Then `python scripts/build_dashboard.py` renders the dashboard.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from grounded.chunking import chunk_document  # noqa: E402
from grounded.embeddings import FastEmbedEmbedder, HashingEmbedder  # noqa: E402
from grounded.evaluation import evaluate_pipeline, load_dataset  # noqa: E402
from grounded.generation import OpenAICompatibleGenerator, TemplateGenerator  # noqa: E402
from grounded.pipeline import GroundedPipeline, PipelineConfig, build_searcher  # noqa: E402
from grounded.tracing import JsonlTracer  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="run_eval", description=__doc__)
    parser.add_argument("--corpus", type=Path, default=REPO / "eval" / "corpus")
    parser.add_argument("--dataset", type=Path, default=REPO / "eval" / "labelled_dataset.jsonl")
    parser.add_argument("--embedder", choices=["fastembed", "hashing"], default="fastembed")
    parser.add_argument("--generator", choices=["template", "llm"], default="template")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--out-dir", type=Path, default=REPO / "var" / "eval_runs")
    parser.add_argument("--trace-dir", type=Path, default=REPO / "var" / "traces")
    args = parser.parse_args(argv)

    chunks = []
    for path in sorted(args.corpus.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".txt"}:
            chunks.extend(chunk_document(path.stem, path.read_text(encoding="utf-8")))
    if not chunks:
        print(f"no documents under {args.corpus}", file=sys.stderr)
        return 2

    embedder = HashingEmbedder() if args.embedder == "hashing" else FastEmbedEmbedder()
    # reads LLM_BASE_URL / LLM_MODEL / LLM_API_KEY when --generator llm
    generator = OpenAICompatibleGenerator() if args.generator == "llm" else TemplateGenerator()

    pipeline = GroundedPipeline(
        build_searcher(chunks, embedder), generator, PipelineConfig(top_k=args.top_k)
    )
    cases = load_dataset(args.dataset)
    result = evaluate_pipeline(
        pipeline, cases, limit=args.limit, tracer=JsonlTracer(args.trace_dir)
    )

    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    out = args.out_dir / f"{stamp}-{args.embedder}-{args.generator}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "run_at": stamp,
        "corpus": str(args.corpus),
        "dataset": str(args.dataset),
        "embedder": getattr(embedder, "name", args.embedder),
        "generator": getattr(generator, "name", args.generator),
        "top_k": args.top_k,
        **result,
    }
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                k: payload[k]
                for k in (
                    "n",
                    "answered_rate_answerable",
                    "abstention_rate_unanswerable",
                    "citation_support_rate",
                    "mean_token_f1",
                    "by_route",
                    "latency_ms",
                )
            },
            indent=1,
        )
    )
    print(f"written: {out.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
