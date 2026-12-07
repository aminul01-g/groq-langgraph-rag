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

    squad = benchmark_sub.add_parser("squad", help="SQuAD v2 grounded-QA benchmark")
    squad.add_argument("--data-dir", type=Path, default=Path("benchmarks/datasets"))
    squad.add_argument("--out", type=Path, default=Path("benchmarks/results"))
    squad.add_argument("--embedder", choices=["fastembed", "hashing"], default="fastembed")
    squad.add_argument(
        "--generator",
        choices=["template", "llm"],
        default="template",
        help="template is the reproducible offline baseline; llm uses env LLM_* settings",
    )
    squad.add_argument("--n-each", type=int, default=100)
    squad.add_argument("--seed", type=int, default=7)
    squad.add_argument("--max-questions", type=int, default=None)

    ask = subparsers.add_parser("ask", help="ask a question against a document corpus")
    ask.add_argument("question")
    ask.add_argument("--corpus", type=Path, default=Path("eval/corpus"))
    ask.add_argument("--embedder", choices=["fastembed", "hashing"], default="fastembed")
    ask.add_argument(
        "--generator",
        choices=["template", "openai-compatible"],
        default="template",
        help="template is the offline extractive baseline; openai-compatible needs an endpoint",
    )
    ask.add_argument("--top-k", type=int, default=5)

    evidence = subparsers.add_parser(
        "evidence", help="map claims and disagreements across a corpus"
    )
    evidence.add_argument("question")
    evidence.add_argument("--corpus", type=Path, default=Path("eval/corpus"))
    evidence.add_argument("--embedder", choices=["fastembed", "hashing"], default="fastembed")
    evidence.add_argument("--top-k", type=int, default=8)
    evidence.add_argument("--json", action="store_true", help="emit the full map as JSON")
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
    if args.command == "benchmark" and args.benchmark == "squad":
        return _run_squad_benchmark(args)
    if args.command == "ask":
        return _run_ask(args)
    if args.command == "evidence":
        return _run_evidence(args)
    return 1


def _run_evidence(args: argparse.Namespace) -> int:
    import json

    from grounded.bm25 import BM25Index
    from grounded.chunking import chunk_document
    from grounded.embeddings import FastEmbedEmbedder, HashingEmbedder
    from grounded.evidence import build_evidence_map
    from grounded.index import DenseIndex
    from grounded.pipeline import HybridSearcher

    embedder = HashingEmbedder() if args.embedder == "hashing" else FastEmbedEmbedder()
    chunks = []
    for path in sorted(args.corpus.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".txt"}:
            chunks.extend(chunk_document(path.stem, path.read_text(encoding="utf-8")))
    if not chunks:
        print(f"No documents found under {args.corpus}", file=sys.stderr)
        return 2
    searcher = HybridSearcher(
        bm25=BM25Index(chunks), dense=DenseIndex.build(chunks, embedder), embedder=embedder
    )
    hits = searcher.search(args.question, k=args.top_k)
    evidence_map = build_evidence_map(args.question, hits)
    if args.json:
        print(json.dumps(evidence_map.to_dict(), indent=2, ensure_ascii=False))
        return 0
    stats = evidence_map.stats()
    print(f"query: {evidence_map.query}")
    print(
        f"claims={stats['claims']} supports={stats['supports']} "
        f"contradictions={stats['contradictions']} related={stats['related']} "
        f"clusters={stats['clusters']} conflicting_clusters={stats['conflictingClusters']}"
    )
    for index, cluster in enumerate(evidence_map.clusters, start=1):
        flag = "  [CONFLICT]" if cluster.has_conflict else ""
        print(f"\nCluster {index}: {cluster.label}{flag}")
        for claim_index in cluster.claim_indices:
            claim = evidence_map.claims[claim_index]
            print(f"  - ({claim.doc_id}) {claim.text[:160]}")
        for link in cluster.links:
            if link.relation == "contradicts":
                print(f"    ! claims {link.left} vs {link.right}: {'; '.join(link.reasons)}")
    if evidence_map.truncated:
        print("\n(note: claim limit reached; increase max_claims in the library API)")
    return 0


def _run_ask(args: argparse.Namespace) -> int:
    import os

    from grounded.chunking import chunk_document
    from grounded.embeddings import FastEmbedEmbedder, HashingEmbedder
    from grounded.generation import (
        Generator,
        OpenAICompatibleGenerator,
        TemplateGenerator,
    )
    from grounded.pipeline import GroundedPipeline, build_searcher

    embedder = HashingEmbedder() if args.embedder == "hashing" else FastEmbedEmbedder()
    chunks = []
    for path in sorted(args.corpus.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".txt"}:
            chunks.extend(chunk_document(path.stem, path.read_text(encoding="utf-8")))
    if not chunks:
        print(f"No documents found under {args.corpus}", file=sys.stderr)
        return 2

    generator: Generator
    if args.generator == "template":
        generator = TemplateGenerator()
    else:
        base_url = os.environ.get("LLM_BASE_URL", "https://openrouter.ai/api/v1")
        model = os.environ.get("LLM_MODEL", "openai/gpt-oss-120b")
        generator = OpenAICompatibleGenerator(base_url=base_url, model=model)

    pipeline = GroundedPipeline(build_searcher(chunks, embedder), generator)
    trace = pipeline.ask(args.question)
    if trace.answer is None or trace.answer.abstained:
        print("INSUFFICIENT_EVIDENCE")
        print(f"route={trace.route} reason={trace.meta.get('abstain_reason', '')}")
        return 0
    print(trace.answer.text)
    print()
    print(f"model={trace.answer.model} route={trace.route}")
    for citation in trace.answer.citations:
        mark = "supported" if citation.supported else "UNSUPPORTED"
        print(f"- [{mark}] {citation.sentence[:120]} ({citation.reason})")
    return 0


def _run_squad_benchmark(args: argparse.Namespace) -> int:
    import os

    from grounded.benchmarks.squad import run_squad
    from grounded.embeddings import FastEmbedEmbedder, HashingEmbedder
    from grounded.generation import Generator, OpenAICompatibleGenerator, TemplateGenerator

    embedder = HashingEmbedder() if args.embedder == "hashing" else FastEmbedEmbedder()
    generator: Generator
    label = "template"
    if args.generator == "llm":
        base_url = os.environ.get("LLM_BASE_URL", "https://openrouter.ai/api/v1")
        model = os.environ.get("LLM_MODEL", "nvidia/nemotron-3.5-lightning:free")
        generator = OpenAICompatibleGenerator(base_url=base_url, model=model)
        label = "llm"
    else:
        generator = TemplateGenerator()
    results = run_squad(
        data_dir=args.data_dir,
        out_dir=args.out,
        embedder=embedder,
        generator=generator,
        n_each=args.n_each,
        seed=args.seed,
        label=label,
        max_questions=args.max_questions,
    )
    metrics = results["metrics"]
    print(
        f"containment={metrics['containment']:.4f} "
        f"token_f1={metrics['token_f1']:.4f} "
        f"retrieval_recall@5={metrics['retrieval_recall@5']:.4f} "
        f"unanswerable_abstain={metrics['unanswerable_abstain_rate']:.4f} "
        f"answerable_abstain={metrics['answerable_abstain_rate']:.4f}"
    )
    return 0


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
