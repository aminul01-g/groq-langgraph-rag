"""Tests for citation parsing, validation, and fail-closed pipeline behaviour."""

from grounded.chunking import chunk_document
from grounded.generation import (
    INSUFFICIENT,
    LLMResult,
    TemplateGenerator,
    parse_cited_sentences,
    validate_citations,
)
from grounded.pipeline import GroundedPipeline
from grounded.types import Chunk, Hit


def _chunks():
    text = (
        "The octopus has three hearts and blue blood. "
        "Its blood uses copper-based hemocyanin instead of iron.\n\n"
        "Photosynthesis converts sunlight into chemical energy in plants. "
        "Chlorophyll absorbs light in leaves."
    )
    return chunk_document("animals", text)


class FakeGenerator:
    name = "fake-test"

    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0

    def generate(self, query, evidence):
        self.calls += 1
        return LLMResult(text=self.text, model=self.name)


def _searcher(chunks):
    def search(query, k):
        import re

        qwords = set(re.findall(r"[a-z0-9]+", query.lower()))
        scored = [(len(set(re.findall(r"[a-z0-9]+", c.text.lower())) & qwords), c) for c in chunks]
        scored.sort(key=lambda item: item[0], reverse=True)
        return [Hit(chunk=c, score=float(s), rank=i + 1) for i, (s, c) in enumerate(scored[:k])]

    return search


def test_parse_and_validate_supported_sentence():
    chunks = _chunks()
    target = chunks[0]
    text = f"The octopus has three hearts and blue blood [{target.chunk_id}]."
    validated = validate_citations(parse_cited_sentences(text), {c.chunk_id: c for c in chunks})
    assert validated[0].supported
    assert validated[0].containment >= 0.55


def test_fabricated_chunk_id_fails_closed():
    chunks = _chunks()
    text = "The octopus has three hearts [deadbeefdeadbeef]."
    validated = validate_citations(parse_cited_sentences(text), {c.chunk_id: c for c in chunks})
    assert not validated[0].supported
    assert "not in retrieved evidence" in validated[0].reason


def test_uncited_sentence_fails_closed():
    chunks = _chunks()
    validated = validate_citations(
        parse_cited_sentences("The octopus has three hearts."), {c.chunk_id: c for c in chunks}
    )
    assert not validated[0].supported
    assert validated[0].reason == "no citation"


def test_pipeline_abstains_on_empty_retrieval_without_calling_generator():
    gen = FakeGenerator("anything")
    pipeline = GroundedPipeline(lambda q, k: [], gen)
    trace = pipeline.ask("anything")
    assert trace.route == "abstain"
    assert trace.answer is not None and trace.answer.abstained
    assert gen.calls == 0


def test_pipeline_abstains_on_insufficient_evidence():
    chunks = _chunks()
    pipeline = GroundedPipeline(_searcher(chunks), FakeGenerator(INSUFFICIENT))
    trace = pipeline.ask("octopus hearts")
    assert trace.route == "abstain"


def test_pipeline_drops_unsupported_sentences():
    chunks = _chunks()
    target = chunks[0]
    text = (
        f"The octopus has three hearts and blue blood [{target.chunk_id}]. "
        "The moon is made of cheese and green rabbits live everywhere [deadbeefdeadbeef]."
    )
    pipeline = GroundedPipeline(_searcher(chunks), FakeGenerator(text))
    trace = pipeline.ask("octopus hearts blood")
    assert trace.route == "retrieve"
    assert trace.answer is not None
    assert "moon is made of cheese" not in trace.answer.text
    assert "three hearts" in trace.answer.text
    flags = [c.supported for c in trace.answer.citations]
    assert flags == [True, False]


def test_pipeline_abstains_when_no_sentence_validates():
    chunks = _chunks()
    pipeline = GroundedPipeline(
        _searcher(chunks), FakeGenerator("Complete nonsense about zebras [deadbeefdeadbeef].")
    )
    trace = pipeline.ask("octopus hearts")
    assert trace.route == "abstain"
    assert trace.meta["abstain_reason"] == "no sentence passed citation validation"


def test_pipeline_abstains_when_generator_raises():
    chunks = _chunks()

    class BoomGenerator:
        name = "boom-test"

        def generate(self, query, evidence):
            raise RuntimeError("provider 404")

    pipeline = GroundedPipeline(_searcher(chunks), BoomGenerator())
    trace = pipeline.ask("octopus hearts")
    assert trace.route == "abstain"
    assert "generation failed" in trace.meta["abstain_reason"]


def test_citation_after_period_attaches_to_preceding_sentence():
    # Regression: "S1. [id1] S2. [id2]." must keep id1 with S1, not S2.
    from grounded.types import Chunk

    first = Chunk(
        chunk_id="a" * 16,
        doc_id="d1",
        text="The octopus has three hearts and blue blood.",
    )
    second = Chunk(
        chunk_id="b" * 16,
        doc_id="d2",
        text="Photosynthesis converts sunlight into chemical energy in plants.",
    )
    chunks = [first, second]
    text = (
        f"The octopus has three hearts and blue blood. [{first.chunk_id}] "
        f"Photosynthesis converts sunlight into energy [{second.chunk_id}]."
    )
    validated = validate_citations(parse_cited_sentences(text), {c.chunk_id: c for c in chunks})
    assert len(validated) == 2
    assert validated[0].chunk_ids == [first.chunk_id]
    assert validated[0].supported
    assert validated[1].chunk_ids == [second.chunk_id]
    assert validated[1].supported


def test_template_generator_skips_diagram_debris():
    diagram_chunk = Chunk(
        chunk_id="c" * 16,
        doc_id="diagram",
        text="┌──────────────┐ │ Backend: port 8000 │ └──────────────┘",
    )
    prose_chunk = Chunk(
        chunk_id="d" * 16,
        doc_id="prose",
        text="The backend runs on port 8000 for local development.",
    )
    result = TemplateGenerator().generate(
        "which port does the backend run on", [diagram_chunk, prose_chunk]
    )
    assert "┌" not in result.text
    assert "port 8000" in result.text


def test_template_generator_produces_supported_sentences():
    chunks = _chunks()
    gen = TemplateGenerator()
    result = gen.generate("how many hearts does an octopus have", chunks)
    validated = validate_citations(
        parse_cited_sentences(result.text), {c.chunk_id: c for c in chunks}
    )
    assert validated and all(v.supported for v in validated)
