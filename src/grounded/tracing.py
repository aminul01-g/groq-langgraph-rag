"""Structured tracing for grounded answers.

One JSON line per answer (a span) written to ``<dir>/traces-YYYY-MM-DD.jsonl``.
Deliberately dependency-free: the point is a durable, greppable record of
route, latency, citation-validation outcome and token cost that a dashboard
or an eval can read without any external service.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


@dataclass
class Span:
    trace_id: str
    timestamp: str
    service: str
    operation: str
    query: str
    route: str
    abstained: bool
    model: str
    latency_ms: float
    timings_ms: dict[str, float]
    hits: int
    citations_total: int
    citations_supported: int
    abstain_reason: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_usd: float | None = None
    request_id: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def span_from_trace(
    trace: Any,
    *,
    latency_s: float | None = None,
    service: str = "grounded",
    operation: str = "ask",
    request_id: str | None = None,
    trace_id: str | None = None,
) -> Span:
    """Build a span from a ``grounded.pipeline.Trace`` (duck-typed)."""
    answer = getattr(trace, "answer", None)
    citations = list(getattr(answer, "citations", []) or [])
    timings = {k: round(float(v), 3) for k, v in (getattr(trace, "timings_ms", {}) or {}).items()}
    latency_ms = (
        round(latency_s * 1000.0, 3) if latency_s is not None else round(sum(timings.values()), 3)
    )
    meta = getattr(trace, "meta", {}) or {}
    return Span(
        trace_id=trace_id or uuid.uuid4().hex,
        timestamp=_utc_now(),
        service=service,
        operation=operation,
        query=str(getattr(trace, "query", ""))[:500],
        route=str(getattr(trace, "route", "unknown")),
        abstained=bool(getattr(answer, "abstained", True)) if answer is not None else True,
        model=str(getattr(answer, "model", "") or ""),
        latency_ms=latency_ms,
        timings_ms=timings,
        hits=len(getattr(trace, "hits", []) or []),
        citations_total=len(citations),
        citations_supported=sum(1 for c in citations if getattr(c, "supported", False)),
        abstain_reason=meta.get("abstain_reason"),
        prompt_tokens=getattr(answer, "prompt_tokens", None) if answer is not None else None,
        completion_tokens=getattr(answer, "completion_tokens", None)
        if answer is not None
        else None,
        cost_usd=getattr(answer, "cost_usd", None) if answer is not None else None,
        request_id=request_id,
    )


class JsonlTracer:
    """Append-only JSONL span writer with daily files."""

    def __init__(self, directory: str | Path, service: str = "grounded") -> None:
        self.directory = Path(directory)
        self.service = service

    def _path_for(self, timestamp: str) -> Path:
        day = timestamp[:10] if len(timestamp) >= 10 else datetime.now(UTC).strftime("%Y-%m-%d")
        return self.directory / f"traces-{day}.jsonl"

    def record(
        self,
        trace: Any,
        *,
        latency_s: float | None = None,
        request_id: str | None = None,
        operation: str = "ask",
        trace_id: str | None = None,
    ) -> Span:
        span = span_from_trace(
            trace,
            latency_s=latency_s,
            service=self.service,
            operation=operation,
            request_id=request_id,
            trace_id=trace_id,
        )
        self.append(span)
        return span

    def append(self, span: Span) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self._path_for(span.timestamp)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(span.to_dict(), ensure_ascii=False) + "\n")

    def spans(self) -> list[dict[str, Any]]:
        if not self.directory.is_dir():
            return []
        rows: list[dict[str, Any]] = []
        for path in sorted(self.directory.glob("traces-*.jsonl")):
            with path.open(encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        rows.sort(key=lambda r: str(r.get("timestamp", "")))
        return rows


def percentile(values: list[float], q: float) -> float:
    """Linear-interpolated percentile; 0.0 for an empty sample."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    pos = (len(ordered) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(ordered) - 1)
    frac = pos - lo
    return float(ordered[lo] + (ordered[hi] - ordered[lo]) * frac)


def summarize_spans(spans: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(spans)
    if not n:
        return {
            "n": 0,
            "by_route": {},
            "by_service": {},
            "abstain_rate": 0.0,
            "citation_support_rate": 0.0,
            "latency_ms": {"p50": 0.0, "p95": 0.0, "max": 0.0},
            "total_cost_usd": 0.0,
            "total_tokens": 0,
            "mean_hits": 0.0,
            "window": {"from": None, "to": None},
        }
    by_route: dict[str, int] = {}
    by_service: dict[str, int] = {}
    latencies: list[float] = []
    total_cost = 0.0
    total_tokens = 0
    citations_total = citations_supported = 0
    abstained = 0
    for s in spans:
        route = str(s.get("route", "unknown"))
        by_route[route] = by_route.get(route, 0) + 1
        service = str(s.get("service", "unknown"))
        by_service[service] = by_service.get(service, 0) + 1
        latencies.append(float(s.get("latency_ms") or 0.0))
        total_cost += float(s.get("cost_usd") or 0.0)
        total_tokens += int(s.get("prompt_tokens") or 0) + int(s.get("completion_tokens") or 0)
        citations_total += int(s.get("citations_total") or 0)
        citations_supported += int(s.get("citations_supported") or 0)
        abstained += 1 if s.get("abstained") else 0
    return {
        "n": n,
        "by_route": by_route,
        "by_service": by_service,
        "abstain_rate": round(abstained / n, 4),
        "citation_support_rate": round(citations_supported / citations_total, 4)
        if citations_total
        else 0.0,
        "latency_ms": {
            "p50": round(percentile(latencies, 0.5), 2),
            "p95": round(percentile(latencies, 0.95), 2),
            "max": round(max(latencies), 2),
        },
        "total_cost_usd": round(total_cost, 6),
        "total_tokens": total_tokens,
        "mean_hits": round(sum(int(s.get("hits") or 0) for s in spans) / n, 2),
        "window": {"from": spans[0].get("timestamp"), "to": spans[-1].get("timestamp")},
    }


def elapsed_ms(started: float) -> float:
    """Convenience for callers timing a call with ``time.perf_counter``."""
    return (time.perf_counter() - started) * 1000.0
