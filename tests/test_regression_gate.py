"""Unit tests for the benchmark regression gate (hand-computed cases).

Boundary arithmetic is spelled out per case: result values carry 4 decimal
places, so e.g. the hybrid baseline 0.7029 minus the 0.02 tolerance is
exactly 0.6829 — a current value of 0.6829 passes, 0.6828 fails.
"""

from __future__ import annotations

import json

from grounded.benchmarks.regression import (
    DEFAULT_TOLERANCE,
    compare_ndcg,
    evaluate_regression,
    main,
)


def _results(methods: dict[str, float], *, embedder: str = "BAAI/bge-small-en-v1.5") -> dict:
    """Minimal scifact-results payload with the given nDCG@10 per method."""

    return {
        "config": {"embedder": embedder},
        "dataset": {
            "documents": 5183,
            "queries_evaluated": 300,
            "checksums": {
                "corpus.jsonl": "aaa",
                "queries.jsonl": "bbb",
                "qrels/test.tsv": "ccc",
            },
        },
        "methods": {name: {"ndcg@10": value} for name, value in methods.items()},
    }


# Committed baseline values (benchmarks/results/scifact-results.json).
BASELINE = _results({"bm25": 0.6481, "dense": 0.7215, "hybrid": 0.7029})
_BASELINE_METHODS = {"bm25": 0.6481, "dense": 0.7215, "hybrid": 0.7029}


def test_default_tolerance_is_two_points():
    assert DEFAULT_TOLERANCE == 0.02


def test_boundary_drop_exactly_at_tolerance_passes():
    # 0.7029 - 0.02 = 0.6829 exactly.
    result = compare_ndcg(0.7029, 0.6829)
    assert result["delta"] == -0.02
    assert result["passed"] is True


def test_drop_one_tick_beyond_tolerance_fails():
    # 0.7029 - 0.6828 = 0.0201 > 0.02.
    result = compare_ndcg(0.7029, 0.6828)
    assert result["delta"] == -0.0201
    assert result["passed"] is False


def test_flat_and_improved_values_pass():
    assert compare_ndcg(0.7029, 0.7029)["passed"] is True
    improved = compare_ndcg(0.7029, 0.7229)
    assert improved["delta"] == 0.02
    assert improved["passed"] is True


def test_custom_tolerance_boundary():
    # 0.7215 - 0.05 = 0.6715 exactly; 0.6714 is beyond.
    assert compare_ndcg(0.7215, 0.6715, tolerance=0.05)["passed"] is True
    assert compare_ndcg(0.7215, 0.6714, tolerance=0.05)["passed"] is False


def test_evaluate_identical_results_passes():
    result = evaluate_regression(BASELINE, _results(_BASELINE_METHODS))
    assert result["passed"] is True
    assert result["errors"] == []
    assert all(m["delta"] == 0.0 for m in result["methods"].values())


def test_evaluate_single_method_beyond_tolerance_fails():
    # Hybrid 0.7029 -> 0.6828 is a 0.0201 drop: beyond the 0.02 tolerance.
    current = _results({"bm25": 0.6481, "dense": 0.7215, "hybrid": 0.6828})
    result = evaluate_regression(BASELINE, current)
    assert result["passed"] is False
    assert result["methods"]["hybrid"]["passed"] is False
    assert result["methods"]["bm25"]["passed"] is True
    assert result["methods"]["dense"]["passed"] is True


def test_evaluate_embedder_mismatch_fails_closed():
    # Identical metrics via a stand-in embedder must still fail: smoke/mock
    # runs never enter the regression gate.
    current = _results(_BASELINE_METHODS, embedder="hashing")
    result = evaluate_regression(BASELINE, current)
    assert result["passed"] is False
    assert any("embedder mismatch" in e for e in result["errors"])


def test_evaluate_checksum_mismatch_fails():
    current = _results(_BASELINE_METHODS)
    current["dataset"]["checksums"]["corpus.jsonl"] = "zzz"
    result = evaluate_regression(BASELINE, current)
    assert result["passed"] is False
    assert any("checksum" in e for e in result["errors"])


def test_evaluate_query_count_mismatch_fails():
    # A partial run (25 of 300 queries) must never compare against the full
    # baseline, even with the real embedder and identical checksums.
    current = _results(_BASELINE_METHODS)
    current["dataset"]["queries_evaluated"] = 25
    result = evaluate_regression(BASELINE, current)
    assert result["passed"] is False
    assert any("queries_evaluated" in e for e in result["errors"])


def test_evaluate_missing_method_fails():
    current = _results({"bm25": 0.6481, "hybrid": 0.7029})
    result = evaluate_regression(BASELINE, current)
    assert result["passed"] is False
    assert any("dense" in e for e in result["errors"])


def test_evaluate_missing_metric_fails():
    current = _results(_BASELINE_METHODS)
    del current["methods"]["hybrid"]["ndcg@10"]
    result = evaluate_regression(BASELINE, current)
    assert result["passed"] is False
    assert any("hybrid" in e for e in result["errors"])


def _write(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_cli_exit_codes(tmp_path, capsys):
    baseline_path = tmp_path / "baseline.json"
    current_path = tmp_path / "current.json"
    _write(baseline_path, BASELINE)

    # Hybrid exactly at the tolerance boundary: 0.7029 -> 0.6829 passes.
    _write(current_path, _results({"bm25": 0.6481, "dense": 0.7215, "hybrid": 0.6829}))
    assert main(["--baseline", str(baseline_path), "--current", str(current_path)]) == 0
    assert "RESULT: PASS" in capsys.readouterr().out

    # One tick beyond: 0.7029 -> 0.6828 fails the gate.
    _write(current_path, _results({"bm25": 0.6481, "dense": 0.7215, "hybrid": 0.6828}))
    assert main(["--baseline", str(baseline_path), "--current", str(current_path)]) == 1
    assert "RESULT: FAIL" in capsys.readouterr().out


def test_cli_unreadable_file_exit_code(tmp_path):
    baseline_path = tmp_path / "baseline.json"
    _write(baseline_path, BASELINE)
    missing = tmp_path / "nope.json"
    assert main(["--baseline", str(baseline_path), "--current", str(missing)]) == 2
