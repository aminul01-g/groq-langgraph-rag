"""Benchmark regression gate for the SciFact retrieval baseline.

Compares a fresh ``scifact-results.json`` against the committed baseline and
fails when any method's nDCG@10 drops by more than the tolerance (default
0.02 absolute). The gate is fail-closed: an embedder or dataset-checksum
mismatch, a missing method, a missing/non-numeric metric, or differing
document/query counts fails the
comparison instead of silently passing. Mock/smoke runs (for example the
hashing stand-in embedder) therefore never enter this gate — their embedder
name differs from the baseline's real model.

Boundary rule: a drop of exactly the tolerance passes; only a drop
*beyond* it fails. Arithmetic uses :class:`decimal.Decimal` over the JSON
numbers' decimal representations, so the 4-decimal result values compare
exactly at the boundary.

CLI::

    python -m grounded.benchmarks.regression \
        --baseline benchmarks/results/scifact-results.json \
        --current /tmp/bench-full/scifact-results.json \
        --tolerance 0.02

Exit codes: 0 = pass, 1 = gate failure (regression or invalid comparison),
2 = unreadable baseline/current file.
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

#: Absolute nDCG@10 drop that still passes. Fixed before measuring; change
#: only with a protocol note in docs/ci-quality-gates.md.
DEFAULT_TOLERANCE = 0.02

#: Headline metric compared against the committed baseline.
PRIMARY_METRIC = "ndcg@10"


def _to_decimal(value: object) -> Decimal | None:
    """Return the exact decimal for a JSON number, or None if not numeric."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return Decimal(str(value))


def compare_ndcg(
    baseline: float, current: float, tolerance: float = DEFAULT_TOLERANCE
) -> dict[str, Any]:
    """Compare one nDCG@10 pair; a drop of exactly ``tolerance`` passes."""

    delta = Decimal(str(current)) - Decimal(str(baseline))
    return {
        "baseline": baseline,
        "current": current,
        "delta": float(delta),
        "passed": delta >= -Decimal(str(tolerance)),
    }


def _nested(payload: dict[str, Any], *keys: str) -> Any:
    node: Any = payload
    for key in keys:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _metric(methods: Any, name: str) -> Decimal | None:
    if not isinstance(methods, dict):
        return None
    entry = methods.get(name)
    if not isinstance(entry, dict):
        return None
    return _to_decimal(entry.get(PRIMARY_METRIC))


def evaluate_regression(
    baseline: dict[str, Any],
    current: dict[str, Any],
    tolerance: float = DEFAULT_TOLERANCE,
) -> dict[str, Any]:
    """Fail-closed regression verdict for two scifact-results payloads."""

    errors: list[str] = []
    if tolerance < 0:
        errors.append(f"invalid tolerance {tolerance}: must be >= 0")

    base_embedder = _nested(baseline, "config", "embedder")
    curr_embedder = _nested(current, "config", "embedder")
    if not isinstance(base_embedder, str) or not isinstance(curr_embedder, str):
        errors.append("missing embedder name in baseline or current results")
    elif base_embedder != curr_embedder:
        errors.append(
            f"embedder mismatch: baseline={base_embedder!r} current={curr_embedder!r} "
            "(smoke/mock stand-in runs never enter the regression gate)"
        )

    base_checksums = _nested(baseline, "dataset", "checksums")
    curr_checksums = _nested(current, "dataset", "checksums")
    if not isinstance(base_checksums, dict) or not isinstance(curr_checksums, dict):
        errors.append("missing dataset checksums in baseline or current results")
    elif base_checksums != curr_checksums:
        errors.append("dataset checksum mismatch: fresh run used different dataset bytes")

    for field in ("documents", "queries_evaluated"):
        base_val = _nested(baseline, "dataset", field)
        curr_val = _nested(current, "dataset", field)
        if (
            isinstance(base_val, bool)
            or isinstance(curr_val, bool)
            or not isinstance(base_val, int)
            or not isinstance(curr_val, int)
        ):
            errors.append(f"missing dataset.{field} in baseline or current results")
        elif base_val != curr_val:
            errors.append(f"dataset.{field} mismatch: baseline={base_val} current={curr_val}")

    base_methods = baseline.get("methods")
    curr_methods = current.get("methods")
    if not isinstance(base_methods, dict) or not base_methods:
        errors.append("baseline results carry no methods")
        base_methods = {}
    if not isinstance(curr_methods, dict):
        errors.append("current results carry no methods")
        curr_methods = {}

    methods: dict[str, Any] = {}
    for name in sorted(base_methods):
        base_dec = _metric(base_methods, name)
        if base_dec is None:
            errors.append(f"{name}: baseline {PRIMARY_METRIC} missing or non-numeric")
            continue
        if not isinstance(curr_methods.get(name), dict):
            errors.append(f"{name}: missing from current results")
            continue
        curr_dec = _metric(curr_methods, name)
        if curr_dec is None:
            errors.append(f"{name}: current {PRIMARY_METRIC} missing or non-numeric")
            continue
        methods[name] = compare_ndcg(float(base_dec), float(curr_dec), tolerance)

    passed = not errors and bool(methods) and all(m["passed"] for m in methods.values())
    return {
        "metric": PRIMARY_METRIC,
        "tolerance": tolerance,
        "passed": passed,
        "methods": methods,
        "errors": errors,
    }


def _load_results(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    try:
        payload: Any = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{path}: top-level JSON value is not an object")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="grounded.benchmarks.regression",
        description="Fail if fresh SciFact nDCG@10 regresses beyond tolerance",
    )
    parser.add_argument(
        "--baseline", type=Path, required=True, help="committed baseline scifact-results.json"
    )
    parser.add_argument(
        "--current", type=Path, required=True, help="fresh scifact-results.json to check"
    )
    parser.add_argument(
        "--tolerance",
        type=float,
        default=DEFAULT_TOLERANCE,
        help="absolute nDCG@10 drop allowed (default: 0.02)",
    )
    args = parser.parse_args(argv)

    try:
        baseline = _load_results(args.baseline)
        current = _load_results(args.current)
    except ValueError as exc:
        print(f"regression gate: {exc}", file=sys.stderr)
        return 2

    result = evaluate_regression(baseline, current, tolerance=args.tolerance)
    print(f"Benchmark regression gate — metric {PRIMARY_METRIC}, tolerance {args.tolerance:g}")
    for name in sorted(result["methods"]):
        entry = result["methods"][name]
        verdict = "PASS" if entry["passed"] else "FAIL"
        print(
            f"{name}: baseline={entry['baseline']:.4f} current={entry['current']:.4f} "
            f"delta={entry['delta']:+.4f} {verdict}"
        )
    for error in result["errors"]:
        print(f"error: {error}", file=sys.stderr)
    print(f"RESULT: {'PASS' if result['passed'] else 'FAIL'}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
