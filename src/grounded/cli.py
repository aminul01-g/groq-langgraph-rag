"""Command-line interface for the retrieval benchmark and harness."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from grounded.benchmarks.scifact import run_scifact


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="grounded", description="Citation-grounded retrieval toolkit"
    )
    parser.add_argument("--version", action="version", version="grounded 0.1.0")
    subparsers = parser.add_subparsers(dest="command", required=True)

    benchmark = subparsers.add_parser("benchmark", help="run a retrieval benchmark")
    benchmark_sub = benchmark.add_subparsers(dest="benchmark", required=True)

    scifact = benchmark_sub.add_parser("scifact", help="BEIR SciFact retrieval benchmark")
    scifact.add_argument("--data-dir", type=Path, default=Path("benchmarks/datasets"))
    scifact.add_argument("--out", type=Path, default=Path("benchmarks/results"))
    scifact.add_argument(
        "--embedder",
        choices=["fastembed", "hashing"],
        default="fastembed",
        help="fastembed uses the local ONNX model; hashing is a test-only stand-in",
    )
    scifact.add_argument("--max-queries", type=int, default=None)
    scifact.add_argument("--rerank", action="store_true", help="reserved for the next tranche")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "benchmark" and args.benchmark == "scifact":
        from grounded.embeddings import FastEmbedEmbedder, HashingEmbedder

        embedder = HashingEmbedder() if args.embedder == "hashing" else FastEmbedEmbedder()
        results = run_scifact(
            data_dir=args.data_dir,
            out_dir=args.out,
            embedder=embedder,
            max_queries=args.max_queries,
        )
        print(render_table(results))
        return 0
    return 1


def render_table(results: dict[str, object]) -> str:
    lines = ["| Method | nDCG@10 | Recall@100 | MRR@10 | p50 ms |"]
    lines.append("|---|---:|---:|---:|---:|")
    methods = results.get("methods", {})
    if isinstance(methods, dict):
        for name, metrics in methods.items():
            if not isinstance(metrics, dict):
                continue
            lines.append(
                f"| {name} | {metrics.get('ndcg@10', 0):.4f} | "
                f"{metrics.get('recall@100', 0):.4f} | {metrics.get('mrr@10', 0):.4f} | "
                f"{metrics.get('latency_p50_ms', 0):.2f} |"
            )
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
