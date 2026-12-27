"""Unit tests for the bounded agentic retrieval controller.

The controller is deterministic, so these are exact-value tests: a change in
policy semantics (when the gate exits, when it abstains) must fail here rather
than silently shift an ablation table.
"""

from __future__ import annotations

import pytest

from grounded.agentic import (
    AgenticPipeline,
    ControllerConfig,
    content_terms,
    coverage,
    lexical_planner,
    make_prf_planner,
)
from grounded.bm25 import BM25Index
from grounded.generation import TemplateGenerator
from grounded.index import DenseIndex
from grounded.pipeline import GroundedPipeline, PipelineConfig, build_searcher
from grounded.types import Chunk, Hit


def _chunks() -> list[Chunk]:
    return [
        Chunk(chunk_id="c1", doc_id="d1", text="The FastAPI backend runs on port 8000 by default."),
        Chunk(chunk_id="c2", doc_id="d2", text="The Streamlit frontend listens on port 8501."),
        Chunk(
            chunk_id="c3", doc_id="d3", text="Deployment uses Docker Compose with three services."
        ),
    ]


def _embedder():
    from grounded.embeddings import HashingEmbedder

    return HashingEmbedder()


def _base(chunks):
    embedder = _embedder()
    return GroundedPipeline(
        build_searcher(chunks, embedder), TemplateGenerator(), PipelineConfig(top_k=3)
    ), embedder


def test_content_terms_drops_question_words_and_duplicates() -> None:
    assert content_terms("Which port does the FastAPI backend run on?") == [
        "port",
        "fastapi",
        "backend",
        "run",
    ]
    assert content_terms("port port PORT") == ["port"]


def test_coverage_is_fraction_of_terms_present() -> None:
    chunks = _chunks()
    assert coverage(["port", "fastapi"], chunks) == 1.0
    assert coverage(["port", "kubernetes"], chunks) == 0.5
    assert coverage([], chunks) == 1.0


def test_lexical_planner_adds_rewrite_only_when_different() -> None:
    plan = lexical_planner("Which port does the backend run on?")
    assert len(plan) == 2
    assert plan[0].startswith("Which port")
    assert plan[1] == "port backend run"
    # A bare keyword query has no interrogative scaffolding to strip.
    assert lexical_planner("port backend run") == ["port backend run"]


def test_plan_arm_always_executes_every_planned_query() -> None:
    chunks = _chunks()
    base, embedder = _base(chunks)
    pipeline = AgenticPipeline(
        bm25=BM25Index(chunks),
        dense=DenseIndex.build(chunks, embedder),
        embedder=embedder,
        base_pipeline=base,
        config=ControllerConfig(plan_queries=True, sufficiency_gate=False),
    )
    hits, ctrl = pipeline.retrieve("Which port does the FastAPI backend run on?")
    assert ctrl.rounds == 2
    assert len(ctrl.queries) == 2
    assert hits and hits[0].chunk.chunk_id == "c1"


def test_gate_exits_early_when_coverage_is_sufficient() -> None:
    """A gate-on arm can only use *fewer* rounds than the same plan with it off."""
    chunks = _chunks()
    base, embedder = _base(chunks)
    pipeline = AgenticPipeline(
        bm25=BM25Index(chunks),
        dense=DenseIndex.build(chunks, embedder),
        embedder=embedder,
        base_pipeline=base,
        config=ControllerConfig(plan_queries=True, sufficiency_gate=True, min_coverage=0.5),
    )
    _, ctrl = pipeline.retrieve("Which port does the FastAPI backend run on?")
    assert ctrl.rounds == 1
    assert ctrl.coverage_scores[0] >= 0.5


def test_abstain_arm_marks_controller_decision_and_pipeline_abstains() -> None:
    chunks = _chunks()
    base, embedder = _base(chunks)
    pipeline = AgenticPipeline(
        bm25=BM25Index(chunks),
        dense=DenseIndex.build(chunks, embedder),
        embedder=embedder,
        base_pipeline=base,
        config=ControllerConfig(
            plan_queries=True,
            sufficiency_gate=True,
            abstain_on_insufficient=True,
            min_coverage=0.9,
        ),
    )
    trace = pipeline.ask("What is the kubernetes ingress tls certificate rotation policy?")
    assert trace.route == "abstain"
    assert trace.meta["controller"]["decision"] == "abstain_insufficient"
    assert trace.answer is not None and trace.answer.abstained is True


def test_disabled_controller_matches_shipped_pipeline() -> None:
    """plan_queries=False + no gate must reproduce the single-shot path exactly."""
    chunks = _chunks()
    base, embedder = _base(chunks)
    controller = AgenticPipeline(
        bm25=BM25Index(chunks),
        dense=DenseIndex.build(chunks, embedder),
        embedder=embedder,
        base_pipeline=base,
        config=ControllerConfig(plan_queries=False),
    )
    question = "Which port does the FastAPI backend run on?"
    shipped = base.ask(question)
    gated = controller.ask(question)
    assert shipped.route == gated.route
    assert (shipped.answer.text if shipped.answer else "") == (
        gated.answer.text if gated.answer else ""
    )
    assert [h.chunk.chunk_id for h in shipped.hits] == [h.chunk.chunk_id for h in gated.hits]


def test_prf_planner_uses_evidence_terms_not_in_the_query() -> None:
    """Expansion terms must come from the retrieved evidence, not the question.

    The planner looks at the top 3 chunks and keeps terms that recur (count >= 2),
    so the fixture supplies three chunks sharing a distinctive term.
    """
    chunks = [
        Chunk(chunk_id="c1", doc_id="d1", text="The FastAPI backend runs on port 8000."),
        Chunk(chunk_id="c2", doc_id="d2", text="FastAPI deployment notes for the backend."),
        Chunk(chunk_id="c3", doc_id="d3", text="FastAPI middleware configuration."),
    ]

    def search(query: str, k: int) -> list[Hit]:
        return [Hit(chunk=c, score=1.0 - i * 0.1, rank=i + 1) for i, c in enumerate(chunks)]

    planner = make_prf_planner(search, terms_from_evidence=2)
    plan = planner("Which port is the backend on?")
    assert len(plan) == 2
    expansion = set(plan[1].split()) - set(plan[0].lower().split())
    assert "fastapi" in expansion
    assert expansion <= {
        "fastapi",
        "runs",
        "8000",
        "deployment",
        "notes",
        "middleware",
        "configuration",
    }


def test_prf_planner_leaves_plan_alone_without_evidence() -> None:
    plan = make_prf_planner(lambda _q, _k: [])("Which port?")
    assert plan == ["Which port?"]


@pytest.mark.parametrize("max_rounds", [1, 2, 5])
def test_max_rounds_caps_the_loop(max_rounds: int) -> None:
    chunks = _chunks()
    base, embedder = _base(chunks)
    pipeline = AgenticPipeline(
        bm25=BM25Index(chunks),
        dense=DenseIndex.build(chunks, embedder),
        embedder=embedder,
        base_pipeline=base,
        config=ControllerConfig(plan_queries=True, max_rounds=max_rounds),
    )
    _, ctrl = pipeline.retrieve("Which port does the FastAPI backend run on?")
    assert ctrl.rounds <= max_rounds
