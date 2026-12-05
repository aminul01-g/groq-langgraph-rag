"""BEIR SciFact retrieval benchmark.

SciFact is a public scientific-claim retrieval dataset distributed with BEIR:
5,183 documents, 300 test queries with graded relevance judgements. It is a
standard, externally defined benchmark, which is the point: the numbers are
comparable to published baselines instead of being measured against a corpus
the author also wrote the questions for.
"""

from __future__ import annotations

import json
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from grounded.bm25 import BM25Index
from grounded.datasets import BeirDataset, download_scifact, load_beir_scifact
from grounded.embeddings import Embedder, HashingEmbedder
from grounded.index import DenseIndex, FusionConfig, reciprocal_rank_fusion
from grounded.metrics import bootstrap_ci, mrr_at_k, ndcg_at_k, recall_at_k
from grounded.types import Chunk, Hit


def corpus_chunks(dataset: BeirDataset) -> list[Chunk]:
    """One chunk per BEIR document (document-level retrieval, as standard)."""

    chunks: list[Chunk] = []
    for doc_id, doc in dataset.corpus.items():
        text = f"{doc['title']}. {doc['text']}".strip()
        chunks.append(Chunk(chunk_id=doc_id, doc_id=doc_id, text=text, title=doc["title"]))
    return chunks


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(pct * len(ordered)))
    return ordered[index]


def evaluate_rankings(
    dataset: BeirDataset,
    rankings: dict[str, list[str]],
    *,
    ks: tuple[int, ...] = (10, 100),
) -> dict[str, Any]:
    """Compute retrieval metrics for one ranked-list-per-query mapping."""

    ndcgs: list[float] = []
    recalls: list[float] = []
    mrrs: list[float] = []
    for query_id, relevance in dataset.qrels.items():
        if not relevance or query_id not in rankings:
            continue
        ranked = rankings[query_id]
        ndcgs.append(ndcg_at_k(ranked, relevance, k=10))
        recalls.append(recall_at_k(ranked, relevance.keys(), k=max(ks)))
        mrrs.append(mrr_at_k(ranked, relevance.keys(), k=10))

    ndcg_ci = bootstrap_ci(ndcgs)
    return {
        "queries": len(ndcgs),
        "ndcg@10": round(float(np.mean(ndcgs)), 4) if ndcgs else 0.0,
        "ndcg@10_ci95": [round(ndcg_ci[0], 4), round(ndcg_ci[1], 4)],
        f"recall@{max(ks)}": round(float(np.mean(recalls)), 4) if recalls else 0.0,
        "mrr@10": round(float(np.mean(mrrs)), 4) if mrrs else 0.0,
    }


def run_scifact(
    *,
    data_dir: Path,
    out_dir: Path,
    embedder: Embedder | None = None,
    max_queries: int | None = None,
    ks: tuple[int, ...] = (10, 100),
) -> dict[str, Any]:
    root = download_scifact(data_dir)
    dataset = load_beir_scifact(root)
    chunks = corpus_chunks(dataset)
    embedder = embedder or HashingEmbedder()

    query_ids = [qid for qid in dataset.qrels if qid in dataset.queries]
    query_ids.sort()
    if max_queries is not None:
        query_ids = query_ids[:max_queries]
    if not query_ids:
        raise ValueError("no queries with relevance judgements found")

    started = time.perf_counter()
    bm25 = BM25Index(chunks)
    dense = DenseIndex.build(chunks, embedder)
    index_ms = (time.perf_counter() - started) * 1000.0

    query_vectors = embedder.embed([dataset.queries[qid] for qid in query_ids])

    configs: dict[str, Callable[[str, np.ndarray], list[Hit]]] = {
        "bm25": lambda qid, _vec: bm25.search(dataset.queries[qid], k=100),
        "dense": lambda _qid, vec: dense.search(vec, k=100),
        "hybrid": lambda qid, vec: reciprocal_rank_fusion(
            [bm25.search(dataset.queries[qid], k=100), dense.search(vec, k=100)],
            k=100,
            config=FusionConfig(rrf_k=60, candidates=100),
        ),
    }

    results: dict[str, Any] = {
        "dataset": {
            "name": "BEIR SciFact",
            "checksums": dataset.checksums,
            "documents": len(chunks),
            "queries_evaluated": len(query_ids),
        },
        "config": {
            "embedder": getattr(embedder, "name", "unknown"),
            "chunking": "one chunk per document (BEIR standard)",
            "bm25": {"k1": bm25.config.k1, "b": bm25.config.b},
            "rrf_k": 60,
            "ks": list(ks),
            "index_build_ms": round(index_ms, 1),
        },
        "methods": {},
    }

    for name, search in configs.items():
        latencies: list[float] = []
        rankings: dict[str, list[str]] = {}
        for row, query_id in enumerate(query_ids):
            start = time.perf_counter()
            hits = search(query_id, query_vectors[row])
            latencies.append((time.perf_counter() - start) * 1000.0)
            rankings[query_id] = [hit.chunk.chunk_id for hit in hits]

        metrics = evaluate_rankings(dataset, rankings, ks=ks)
        metrics["latency_p50_ms"] = round(statistics.median(latencies), 3)
        metrics["latency_p95_ms"] = round(_percentile(latencies, 0.95), 3)
        results["methods"][name] = metrics

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "scifact-results.json").write_text(
        json.dumps(results, indent=2, sort_keys=True), encoding="utf-8"
    )
    (out_dir / "scifact-results.md").write_text(render_markdown(results), encoding="utf-8")
    return results


def render_markdown(results: dict[str, Any]) -> str:
    dataset: dict[str, Any] = results["dataset"]
    config: dict[str, Any] = results["config"]
    methods: dict[str, Any] = results["methods"]
    lines = [
        "# BEIR SciFact — retrieval baseline",
        "",
        f"- Documents: {dataset['documents']:,}",
        f"- Queries evaluated: {dataset['queries_evaluated']}",
        f"- Embedder: `{config['embedder']}`",
        f"- Index build: {config['index_build_ms']:.0f} ms",
        "",
        "| Method | nDCG@10 | 95% CI | Recall@100 | MRR@10 | p50 ms | p95 ms |",
        "|---|---:|---|---:|---:|---:|---:|",
    ]
    for name, metrics in methods.items():
        ci = metrics["ndcg@10_ci95"]
        lines.append(
            f"| {name} | {metrics['ndcg@10']:.4f} | [{ci[0]:.3f}, {ci[1]:.3f}] | "
            f"{metrics['recall@100']:.4f} | {metrics['mrr@10']:.4f} | "
            f"{metrics['latency_p50_ms']:.2f} | {metrics['latency_p95_ms']:.2f} |"
        )
    lines += [
        "",
        "Reproduce:",
        "",
        "```bash",
        "python -m grounded.cli benchmark scifact --embedder fastembed",
        "```",
        "",
        "SciFact is a public BEIR benchmark; the qrels are external and were not",
        "authored by this project.",
    ]
    return "\n".join(lines) + "\n"
