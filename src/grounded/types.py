"""Core value objects shared across ingestion, retrieval, generation and evaluation.

The types are intentionally small and immutable so that a trace produced by one
component can be serialised, compared and evaluated by another without hidden
state. ``chunk_id`` is content-addressed, which makes benchmark results stable
across re-ingestion and lets qrels refer to evidence that can be verified.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Route = Literal["retrieve", "answer", "abstain", "web"]


@dataclass(frozen=True, slots=True)
class Chunk:
    """A retrievable unit of text with a stable, content-addressed identity."""

    chunk_id: str
    doc_id: str
    text: str
    title: str = ""
    start: int = 0
    end: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "title": self.title,
            "text": self.text,
            "start": self.start,
            "end": self.end,
        }


@dataclass(frozen=True, slots=True)
class Hit:
    """One ranked retrieval result."""

    chunk: Chunk
    score: float
    rank: int
    source: str = "dense"

    def as_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk.chunk_id,
            "doc_id": self.chunk.doc_id,
            "score": round(self.score, 6),
            "rank": self.rank,
            "source": self.source,
        }


@dataclass(frozen=True, slots=True)
class Citation:
    """A sentence-level claim mapped to the evidence chunk it cites."""

    sentence: str
    chunk_id: str | None
    quote: str | None
    supported: bool
    reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "sentence": self.sentence,
            "chunk_id": self.chunk_id,
            "quote": self.quote,
            "supported": self.supported,
            "reason": self.reason,
        }


@dataclass
class Answer:
    """A generated answer plus the evidence trail needed to audit it."""

    text: str
    citations: list[Citation] = field(default_factory=list)
    abstained: bool = False
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0

    @property
    def unsupported_sentences(self) -> list[Citation]:
        return [c for c in self.citations if not c.supported]


@dataclass
class Trace:
    """Everything the system did for one query, in order."""

    query: str
    route: Route = "retrieve"
    hits: list[Hit] = field(default_factory=list)
    answer: Answer | None = None
    timings_ms: dict[str, float] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "route": self.route,
            "hits": [h.as_dict() for h in self.hits],
            "answer": None
            if self.answer is None
            else {
                "text": self.answer.text,
                "abstained": self.answer.abstained,
                "model": self.answer.model,
                "prompt_tokens": self.answer.prompt_tokens,
                "completion_tokens": self.answer.completion_tokens,
                "cost_usd": self.answer.cost_usd,
                "citations": [c.as_dict() for c in self.answer.citations],
            },
            "timings_ms": {k: round(v, 2) for k, v in self.timings_ms.items()},
            "meta": self.meta,
        }
