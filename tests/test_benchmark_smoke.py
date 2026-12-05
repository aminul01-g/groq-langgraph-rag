"""End-to-end benchmark smoke test on a tiny synthetic BEIR fixture.

Exercises dataset loading, indexing (BM25 + dense + hybrid) and result
writing without network or model downloads. The numbers produced here are a
harness check, not a benchmark claim.
"""

from __future__ import annotations

import json
from pathlib import Path

from grounded.benchmarks.scifact import run_scifact
from grounded.embeddings import HashingEmbedder


def _write_fixture(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    corpus = [
        {"_id": "d1", "title": "Octopuses", "text": "The octopus has three hearts and blue blood."},
        {"_id": "d2", "title": "Plants", "text": "Photosynthesis converts sunlight into energy."},
        {"_id": "d3", "title": "Heart", "text": "The human heart pumps blood through the body."},
    ]
    (root / "corpus.jsonl").write_text(
        "\n".join(json.dumps(row) for row in corpus) + "\n", encoding="utf-8"
    )
    (root / "queries.jsonl").write_text(
        json.dumps({"_id": "q1", "text": "how many hearts does an octopus have"}) + "\n",
        encoding="utf-8",
    )
    qrels = root / "qrels"
    qrels.mkdir(exist_ok=True)
    (qrels / "test.tsv").write_text("query-id\tcorpus-id\tscore\nq1\td1\t1\n", encoding="utf-8")


def test_scifact_benchmark_smoke(tmp_path):
    data_dir = tmp_path / "data"
    _write_fixture(data_dir / "scifact")

    results = run_scifact(
        data_dir=data_dir,
        out_dir=tmp_path / "out",
        embedder=HashingEmbedder(),
        max_queries=1,
    )

    assert results["dataset"]["documents"] == 3
    assert results["dataset"]["queries_evaluated"] == 1
    for method in ("bm25", "dense", "hybrid"):
        assert method in results["methods"]
        assert 0.0 <= results["methods"][method]["ndcg@10"] <= 1.0
    assert (tmp_path / "out" / "scifact-results.json").exists()
    assert (tmp_path / "out" / "scifact-results.md").exists()
