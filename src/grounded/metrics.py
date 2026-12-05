"""Retrieval metrics with explicit definitions.

Every function takes a ranked list of document/chunk ids and a mapping of
relevant ids, and returns a float in ``[0, 1]``. Definitions follow the
standard IR literature (TREC/IR evaluation) and are unit-tested against
hand-computed examples.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

import numpy as np


def _ranked_prefix(ranked: Sequence[str], k: int) -> list[str]:
    if k <= 0:
        raise ValueError("k must be positive")
    return list(ranked[:k])


def recall_at_k(ranked: Sequence[str], relevant: Iterable[str], k: int) -> float:
    relevant_set = set(relevant)
    if not relevant_set:
        return 0.0
    retrieved = set(_ranked_prefix(ranked, k))
    return len(retrieved & relevant_set) / len(relevant_set)


def precision_at_k(ranked: Sequence[str], relevant: Iterable[str], k: int) -> float:
    relevant_set = set(relevant)
    if k <= 0:
        raise ValueError("k must be positive")
    hits = sum(1 for doc_id in _ranked_prefix(ranked, k) if doc_id in relevant_set)
    return hits / k


def mrr_at_k(ranked: Sequence[str], relevant: Iterable[str], k: int) -> float:
    relevant_set = set(relevant)
    for rank, doc_id in enumerate(_ranked_prefix(ranked, k), start=1):
        if doc_id in relevant_set:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(
    ranked: Sequence[str],
    relevance: dict[str, float],
    k: int,
) -> float:
    """Normalised discounted cumulative gain with exponential gain."""

    if k <= 0:
        raise ValueError("k must be positive")
    gains = [relevance.get(doc_id, 0.0) for doc_id in _ranked_prefix(ranked, k)]
    dcg = sum((2.0**gain - 1.0) / math.log2(rank + 1) for rank, gain in enumerate(gains, start=1))
    ideal = sorted(relevance.values(), reverse=True)[:k]
    idcg = sum((2.0**gain - 1.0) / math.log2(rank + 1) for rank, gain in enumerate(ideal, start=1))
    return dcg / idcg if idcg else 0.0


def mean(values: Sequence[float]) -> float:
    return float(np.mean(values)) if values else 0.0


def bootstrap_ci(
    values: Sequence[float],
    *,
    n_boot: int = 2000,
    alpha: float = 0.05,
    seed: int = 42,
) -> tuple[float, float]:
    """Percentile bootstrap confidence interval for a mean.

    Reported next to every headline metric: with 300 SciFact queries the
    interval is wide enough that small differences between retrievers should
    not be over-read.
    """

    if not values:
        return (0.0, 0.0)
    rng = np.random.default_rng(seed)
    array = np.asarray(values, dtype=np.float64)
    indices = rng.integers(0, len(array), size=(n_boot, len(array)))
    means = array[indices].mean(axis=1)
    low, high = np.quantile(means, [alpha / 2, 1 - alpha / 2])
    return (float(low), float(high))


def token_f1(prediction: str, reference: str) -> float:
    """Bag-of-words F1 between a prediction and a reference answer (SQuAD-style)."""

    pred_tokens = prediction.lower().split()
    ref_tokens = reference.lower().split()
    if not pred_tokens or not ref_tokens:
        return 0.0
    from collections import Counter

    common = Counter(pred_tokens) & Counter(ref_tokens)
    overlap = sum(common.values())
    if overlap == 0:
        return 0.0
    precision = overlap / len(pred_tokens)
    recall = overlap / len(ref_tokens)
    return 2 * precision * recall / (precision + recall)


def exact_match(prediction: str, reference: str) -> float:
    """Normalised exact match (lowercased, whitespace-collapsed)."""

    def norm(text: str) -> str:
        return " ".join(text.lower().split())

    return 1.0 if norm(prediction) == norm(reference) else 0.0
