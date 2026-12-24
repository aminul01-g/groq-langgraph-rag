"""In-process grounded evaluation over a labelled question set.

Unlike ``eval/evaluate_rag.py`` (which calls a running HTTP service), this
module scores a ``GroundedPipeline`` directly. It is what the MCP
``evaluate_grounding`` tool and the dashboard builder use, so a single run
produces both the metric record and the trace spans.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from grounded.tracing import JsonlTracer, percentile

TOKEN = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class EvalCase:
    question: str
    reference_answer: str | None
    answerable: bool
    source_section: str = ""


def load_dataset(path: str | Path) -> list[EvalCase]:
    cases: list[EvalCase] = []
    with Path(path).open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            cases.append(
                EvalCase(
                    question=str(raw["question"]),
                    reference_answer=raw.get("reference_answer"),
                    answerable=bool(raw.get("answerable", raw.get("reference_answer") is not None)),
                    source_section=str(raw.get("source_section", "")),
                )
            )
    return cases


def token_f1(prediction: str, reference: str) -> float:
    pred = TOKEN.findall(str(prediction).lower())
    ref = TOKEN.findall(str(reference).lower())
    if not pred or not ref:
        return 0.0
    common = 0
    remaining = list(ref)
    for token in pred:
        if token in remaining:
            remaining.remove(token)
            common += 1
    if common == 0:
        return 0.0
    precision = common / len(pred)
    recall = common / len(ref)
    return 2 * precision * recall / (precision + recall)


def evaluate_pipeline(
    pipeline: Any,
    cases: list[EvalCase],
    *,
    limit: int | None = None,
    tracer: JsonlTracer | None = None,
) -> dict[str, Any]:
    selected = cases[:limit] if limit else cases
    rows: list[dict[str, Any]] = []
    latencies: list[float] = []
    f1_scores: list[float] = []
    citations_total = citations_supported = 0
    answerable = unanswerable = answered_answerable = abstained_unanswerable = 0
    by_route: dict[str, int] = {}

    for case in selected:
        started = time.perf_counter()
        trace = pipeline.ask(case.question)
        latency_ms = (time.perf_counter() - started) * 1000.0
        if tracer is not None:
            tracer.record(trace, latency_s=latency_ms / 1000.0, operation="eval")
        latencies.append(latency_ms)
        by_route[trace.route] = by_route.get(trace.route, 0) + 1
        answer = trace.answer
        text = (answer.text if answer else "") or ""
        abstained = bool(answer.abstained) if answer else True
        citations = list(getattr(answer, "citations", []) or []) if answer else []
        citations_total += len(citations)
        citations_supported += sum(1 for c in citations if c.supported)
        f1 = 0.0
        if case.answerable:
            answerable += 1
            if not abstained:
                answered_answerable += 1
            if case.reference_answer:
                f1 = token_f1(text, case.reference_answer)
                f1_scores.append(f1)
        else:
            unanswerable += 1
            if abstained:
                abstained_unanswerable += 1
        rows.append(
            {
                "question": case.question,
                "answerable": case.answerable,
                "route": trace.route,
                "abstained": abstained,
                "latency_ms": round(latency_ms, 2),
                "token_f1": round(f1, 4),
                "citations_total": len(citations),
                "citations_supported": sum(1 for c in citations if c.supported),
                "abstain_reason": trace.meta.get("abstain_reason"),
            }
        )

    n = len(selected)
    return {
        "n": n,
        "answerable": answerable,
        "unanswerable": unanswerable,
        "answered_rate_answerable": round(answered_answerable / answerable, 4)
        if answerable
        else 0.0,
        "abstention_rate_unanswerable": round(abstained_unanswerable / unanswerable, 4)
        if unanswerable
        else 0.0,
        "citation_support_rate": round(citations_supported / citations_total, 4)
        if citations_total
        else 0.0,
        "mean_token_f1": round(sum(f1_scores) / len(f1_scores), 4) if f1_scores else 0.0,
        "by_route": by_route,
        "latency_ms": {
            "p50": round(percentile(latencies, 0.5), 2),
            "p95": round(percentile(latencies, 0.95), 2),
        },
        "rows": rows,
    }
