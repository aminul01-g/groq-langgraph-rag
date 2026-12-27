"""Bounded agentic retrieval controller.

The point of this module is an **ablation you can defend**: does a multi-step
retrieval policy (plan -> retrieve -> check sufficiency -> retrieve again ->
abstain) beat the shipped single-shot pipeline on grounded QA, and at what
latency cost?

Design constraints, deliberately:

- **Deterministic policy.** The controller never calls a model. The "plan" is a
  lexical rewrite (content-word form of the question), the "sufficiency check"
  is term coverage over retrieved evidence, and every decision is recorded on
  the trace. That makes the result reproducible on any CPU with no API key, and
  it keeps the claim honest: this is an agentic *control policy*, not an LLM
  agent. An LLM policy can be plugged in through `Planner` without changing the
  measurement.
- **Fail closed.** Insufficient evidence abstains with a recorded reason; it
  never guesses.
- **One variable at a time.** `ControllerConfig` has three independent switches
  so the ablation can add planning, re-retrieval and the abstain gate
  separately (see `scripts/run_ablation.py`).
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from grounded.bm25 import BM25Index
from grounded.generation import Generator
from grounded.index import DenseIndex, reciprocal_rank_fusion
from grounded.types import Answer, Chunk, Hit, Trace

TOKEN = re.compile(r"[a-z0-9][a-z0-9_+-]*")
QUESTION_WORDS = {
    "what",
    "which",
    "who",
    "whom",
    "whose",
    "when",
    "where",
    "why",
    "how",
    "is",
    "are",
    "was",
    "were",
    "do",
    "does",
    "did",
    "can",
    "could",
    "should",
    "would",
    "will",
    "may",
    "might",
    "must",
    "the",
    "a",
    "an",
    "of",
    "in",
    "on",
    "for",
    "to",
    "with",
    "by",
    "at",
    "from",
    "and",
    "or",
    "not",
    "it",
    "its",
    "this",
    "that",
    "these",
    "those",
    "there",
    "here",
    "i",
    "we",
    "you",
    "my",
}


def content_terms(query: str) -> list[str]:
    """Content words of a question, order preserved, deduplicated."""
    seen: set[str] = set()
    out: list[str] = []
    for token in TOKEN.findall(query.lower()):
        if token in QUESTION_WORDS or len(token) < 2:
            continue
        if token in seen:
            continue
        seen.add(token)
        out.append(token)
    return out


def coverage(terms: Sequence[str], evidence: Sequence[Chunk]) -> float:
    """Fraction of *terms* that appear in the concatenated evidence text."""
    if not terms:
        return 1.0
    blob = " ".join(chunk.text.lower() for chunk in evidence)
    present = sum(1 for term in terms if term in blob)
    return present / len(terms)


class Planner(Protocol):
    """Turns a question into an ordered list of retrieval queries."""

    def __call__(self, query: str) -> list[str]: ...


def lexical_planner(query: str) -> list[str]:
    """Deterministic plan: the question, then its content-word form.

    The second query is what an agent's query-rewrite step usually produces —
    the same question stripped of interrogative scaffolding. Two queries, not
    five: every extra query costs a retrieval pass and a fusion candidate.
    """
    terms = content_terms(query)
    rewritten = " ".join(terms)
    plan = [query]
    if rewritten and rewritten.lower() != query.strip().lower():
        plan.append(rewritten)
    return plan


def make_prf_planner(
    search: Callable[[str, int], list[Hit]], *, terms_from_evidence: int = 4
) -> Planner:
    """Pseudo-relevance-feedback planner: the plan depends on what round 1 found.

    This is the arm that separates *agentic shape* from *agentic information
    gain*. A lexical rewrite re-asks the same question, so it cannot change the
    retrieved set. PRF reads the first round's top chunks, takes their most
    distinctive content terms that the query did not contain, and asks a
    genuinely different question with them.
    """

    def planner(query: str) -> list[str]:
        plan = [query]
        first = search(query, 5)
        if not first:
            return plan
        query_terms = set(content_terms(query))
        frequency: dict[str, int] = {}
        for hit in first[:3]:
            for token in TOKEN.findall(hit.chunk.text.lower()):
                if len(token) < 4 or token in query_terms or token in QUESTION_WORDS:
                    continue
                frequency[token] = frequency.get(token, 0) + 1
        ranked = sorted(frequency.items(), key=lambda item: (-item[1], item[0]))
        expansion = [term for term, count in ranked[:terms_from_evidence] if count >= 2]
        if expansion:
            plan.append(" ".join(content_terms(query) + expansion))
        return plan

    return planner


@dataclass(frozen=True, slots=True)
class ControllerConfig:
    """One switch per ablation arm. All on = the full controller."""

    plan_queries: bool = True
    sufficiency_gate: bool = False
    abstain_on_insufficient: bool = False
    top_k: int = 5
    min_coverage: float = 0.5
    max_rounds: int = 2


@dataclass
class ControllerTrace:
    """Per-question record of what the controller decided and why."""

    rounds: int = 0
    queries: list[str] = field(default_factory=list)
    coverage_scores: list[float] = field(default_factory=list)
    decision: str = "answer"  # answer | abstain_insufficient | abstain_error


class AgenticPipeline:
    """Retrieval controller wrapped around the shipped generate-and-validate stage.

    Reuses `GroundedPipeline`'s generation/validation logic for the final
    answer, so the only thing that varies between arms is the retrieval policy.
    """

    def __init__(
        self,
        *,
        bm25: BM25Index,
        dense: DenseIndex,
        embedder: Any,
        base_pipeline: Any,
        config: ControllerConfig | None = None,
        planner: Planner = lexical_planner,
    ) -> None:
        self.bm25 = bm25
        self.dense = dense
        self.embedder = embedder
        self.base = base_pipeline  # GroundedPipeline: generate + cite + validate
        self.config = config or ControllerConfig()
        self.planner = planner

    # -- retrieval ---------------------------------------------------------
    def _search(self, query: str, k: int) -> list[Hit]:
        vector = self.embedder.embed([query])[0]
        return reciprocal_rank_fusion(
            [
                self.bm25.search(query, k=max(k * 4, 20)),
                self.dense.search(vector, k=max(k * 4, 20)),
            ],
            k=k,
        )

    def _plan(self, query: str) -> list[str]:
        return self.planner(query) if self.config.plan_queries else [query]

    def retrieve(self, query: str, k: int | None = None) -> tuple[list[Hit], ControllerTrace]:
        limit = k or self.config.top_k
        trace = ControllerTrace()
        queries = self._plan(query)
        trace.queries = list(queries)
        terms = content_terms(query)

        hits: list[Hit] = []
        # The plan is executed in order. The sufficiency gate is an *early exit*:
        # it stops once the evidence already covers the question, so a gate-on
        # arm can only ever use fewer rounds than the same plan with it off.
        for round_index, planned in enumerate(queries[: self.config.max_rounds], start=1):
            trace.rounds = round_index
            found = self._search(planned, limit)
            hits = reciprocal_rank_fusion([hits, found], k=limit) if hits else found
            score = coverage(terms, [hit.chunk for hit in hits])
            trace.coverage_scores.append(round(score, 4))
            if self.config.sufficiency_gate and score >= self.config.min_coverage:
                break

        if (
            self.config.abstain_on_insufficient
            and trace.coverage_scores
            and trace.coverage_scores[-1] < self.config.min_coverage
        ):
            trace.decision = "abstain_insufficient"
        return hits, trace

    # -- ask ---------------------------------------------------------------
    def ask(self, query: str) -> Trace:
        started = time.perf_counter()
        hits, ctrl = self.retrieve(query)
        retrieve_ms = (time.perf_counter() - started) * 1000.0

        if ctrl.decision == "abstain_insufficient":
            return Trace(
                query=query,
                hits=hits,
                route="abstain",
                answer=Answer(text="", abstained=True, model=self.base.generator.name),
                timings_ms={"retrieve_ms": retrieve_ms},
                meta={
                    "abstain_reason": "evidence coverage below threshold",
                    "controller": ctrl.__dict__,
                },
            )

        result: Trace = self.base.ask_with_hits(query, hits)
        result.timings_ms = {**result.timings_ms, "retrieve_ms": retrieve_ms}
        result.meta["controller"] = ctrl.__dict__
        return result


def build_agentic(
    chunks: Sequence[Chunk],
    embedder: Any,
    *,
    generator: Generator,
    base_pipeline: Any,
    config: ControllerConfig | None = None,
) -> AgenticPipeline:
    return AgenticPipeline(
        bm25=BM25Index(list(chunks)),
        dense=DenseIndex.build(chunks, embedder),
        embedder=embedder,
        base_pipeline=base_pipeline,
        config=config,
    )


def planner_from_callable(fn: Callable[[str], list[str]]) -> Planner:
    """Adapt a plain callable to the Planner protocol (explicit, type-checked)."""

    def planner(query: str) -> list[str]:
        return fn(query)

    return planner
