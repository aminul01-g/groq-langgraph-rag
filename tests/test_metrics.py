"""Unit tests for retrieval metrics against hand-computed values."""

from grounded.metrics import (
    mrr_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
)


def test_recall_and_precision_basic():
    ranked = ["a", "b", "c", "d"]
    relevant = {"a", "c", "e"}
    assert recall_at_k(ranked, relevant, 4) == 2 / 3
    assert precision_at_k(ranked, relevant, 4) == 0.5
    assert precision_at_k(ranked, relevant, 2) == 0.5
    assert mrr_at_k(ranked, relevant, 4) == 1.0  # first relevant hit is at rank 1
    assert mrr_at_k(["x", "a"], relevant, 4) == 0.5  # first relevant hit at rank 2


def test_mrr_zero_when_absent():
    assert mrr_at_k(["x", "y"], {"z"}, 2) == 0.0


def test_ndcg_perfect_ordering():
    relevance = {"a": 1.0, "b": 1.0}
    assert ndcg_at_k(["a", "b"], relevance, 2) == 1.0


def test_ndcg_penalises_worse_ordering_of_graded_relevance():
    relevance = {"a": 2.0, "b": 1.0}
    perfect = ndcg_at_k(["a", "b"], relevance, 2)
    reversed_order = ndcg_at_k(["b", "a"], relevance, 2)
    assert perfect == 1.0
    assert reversed_order < perfect  # 0.797 by the exponential-gain definition


def test_empty_relevance_is_not_a_nan():
    assert recall_at_k(["a"], set(), 1) == 0.0
