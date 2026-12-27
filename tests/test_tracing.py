"""Tests for the JSONL span tracer and its summarizer."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from grounded.tracing import JsonlTracer, percentile, span_from_trace, summarize_spans


def _fake_trace(route: str = "retrieve", abstained: bool = False) -> SimpleNamespace:
    citation = SimpleNamespace(
        sentence="hello world", chunk_id="c1", supported=True, reason="supported"
    )
    answer = SimpleNamespace(
        text="hello world [c1]" if not abstained else "",
        abstained=abstained,
        model="template-extractive-v1",
        citations=[citation] if not abstained else [],
        prompt_tokens=10,
        completion_tokens=5,
        cost_usd=0.0001,
    )
    return SimpleNamespace(
        query="what port?",
        route=route,
        answer=answer,
        hits=[1, 2],
        timings_ms={"retrieve_ms": 4.0, "generate_ms": 6.0},
        meta={} if not abstained else {"abstain_reason": "no evidence retrieved"},
    )


def test_span_from_trace_roundtrip(tmp_path) -> None:
    span = span_from_trace(_fake_trace(), latency_s=0.0123, request_id="req-1")
    assert span.route == "retrieve"
    assert span.abstained is False
    assert span.latency_ms == 12.3
    assert span.citations_total == 1
    assert span.citations_supported == 1
    assert span.request_id == "req-1"

    tracer = JsonlTracer(tmp_path)
    tracer.append(span)
    tracer.append(span_from_trace(_fake_trace(route="abstain", abstained=True)))
    rows = tracer.spans()
    assert len(rows) == 2
    assert rows[0]["route"] == "retrieve"
    assert rows[1]["abstained"] is True


def test_latency_falls_back_to_timings() -> None:
    span = span_from_trace(_fake_trace())
    assert span.latency_ms == 10.0  # 4.0 + 6.0 from timings_ms


def test_summarize_spans(tmp_path) -> None:
    tracer = JsonlTracer(tmp_path)
    tracer.append(span_from_trace(_fake_trace(), latency_s=0.05))
    tracer.append(span_from_trace(_fake_trace(route="abstain", abstained=True), latency_s=0.10))
    summary = summarize_spans(tracer.spans())
    assert summary["n"] == 2
    assert summary["by_route"] == {"retrieve": 1, "abstain": 1}
    assert summary["by_service"] == {"grounded": 2}
    assert summary["abstain_rate"] == 0.5
    assert summary["citation_support_rate"] == 1.0
    assert summary["latency_ms"]["p50"] == 75.0
    assert summary["total_cost_usd"] > 0
    assert summary["total_tokens"] == 30


def test_summarize_empty() -> None:
    summary = summarize_spans([])
    assert summary["n"] == 0
    assert summary["latency_ms"]["p50"] == 0.0


def test_percentile() -> None:
    assert percentile([], 0.5) == 0.0
    assert percentile([5.0], 0.5) == 5.0
    assert percentile([1.0, 2.0, 3.0, 4.0], 0.5) == 2.5
    assert percentile([1.0, 2.0, 3.0, 4.0], 0.95) == pytest.approx(3.85)
