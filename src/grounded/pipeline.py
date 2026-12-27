"""End-to-end grounded pipeline: retrieve → generate → validate → answer.

The pipeline's contract is fail-closed. It abstains (rather than answering)
when retrieval returns nothing, when the generator reports insufficient
evidence, or when no generated sentence survives citation validation. Every
step is recorded in a :class:`~grounded.types.Trace` so the behaviour can be
audited and evaluated without re-running the model.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from grounded.bm25 import BM25Index
from grounded.embeddings import Embedder
from grounded.generation import (
    GenerationResult,
    Generator,
    SentenceCitation,
    contains_abstention,
    parse_cited_sentences,
    validate_citations,
)
from grounded.index import DenseIndex, FusionConfig, reciprocal_rank_fusion
from grounded.types import Answer, Chunk, Citation, Hit, Trace


class HybridSearcher:
    """Callable searcher combining BM25 and dense retrieval with RRF fusion."""

    def __init__(
        self,
        *,
        bm25: BM25Index,
        dense: DenseIndex,
        embedder: Embedder,
        fusion: FusionConfig | None = None,
        candidates: int = 100,
    ) -> None:
        self.bm25 = bm25
        self.dense = dense
        self.embedder = embedder
        self.fusion = fusion or FusionConfig()
        self.candidates = candidates

    def search(self, query: str, k: int = 5) -> list[Hit]:
        query_vector = self.embedder.embed([query])[0]
        return reciprocal_rank_fusion(
            [
                self.bm25.search(query, k=self.candidates),
                self.dense.search(query_vector, k=self.candidates),
            ],
            k=k,
            config=self.fusion,
        )


def build_searcher(chunks: Sequence[Chunk], embedder: Embedder) -> HybridSearcher:
    return HybridSearcher(
        bm25=BM25Index(list(chunks)),
        dense=DenseIndex.build(chunks, embedder),
        embedder=embedder,
    )


@dataclass(frozen=True, slots=True)
class PipelineConfig:
    top_k: int = 5
    containment_threshold: float = 0.55
    drop_unsupported: bool = True


def _to_citations(validated: Sequence[SentenceCitation]) -> list[Citation]:
    return [
        Citation(
            sentence=item.sentence,
            chunk_id=item.chunk_ids[0] if item.chunk_ids else None,
            quote=None,
            supported=item.supported,
            reason=item.reason,
        )
        for item in validated
    ]


class GroundedPipeline:
    """Retrieve evidence, generate a cited answer, validate every sentence."""

    def __init__(
        self,
        searcher: Callable[[str, int], list[Hit]] | HybridSearcher,
        generator: Generator,
        config: PipelineConfig | None = None,
    ) -> None:
        self.searcher = searcher
        self.generator = generator
        self.config = config or PipelineConfig()

    def retrieve(self, query: str, k: int | None = None) -> list[Hit]:
        """Retrieve evidence for *query* without generating an answer."""
        limit = k or self.config.top_k
        if isinstance(self.searcher, HybridSearcher):
            return self.searcher.search(query, k=limit)
        return self.searcher(query, limit)

    def ask(self, query: str) -> Trace:
        timings: dict[str, float] = {}
        started = time.perf_counter()
        hits = self.retrieve(query)
        timings["retrieve_ms"] = (time.perf_counter() - started) * 1000.0
        return self.ask_with_hits(query, hits, timings=timings)

    def ask_with_hits(
        self,
        query: str,
        hits: list[Hit],
        timings: dict[str, float] | None = None,
    ) -> Trace:
        """Generate, cite and validate against evidence that is already retrieved.

        Split out so a retrieval controller (see ``grounded.agentic``) can vary
        only the retrieval policy and keep the answer stage identical.
        """
        timings = dict(timings or {})

        trace = Trace(query=query, hits=hits, timings_ms=timings)
        if not hits:
            trace.route = "abstain"
            trace.answer = Answer(text="", abstained=True, model=self.generator.name)
            trace.meta["abstain_reason"] = "no evidence retrieved"
            return trace

        started = time.perf_counter()
        try:
            result: GenerationResult = self._generate(query, [h.chunk for h in hits])
        except Exception as exc:  # provider outage must fail closed, not crash
            timings["generate_ms"] = (time.perf_counter() - started) * 1000.0
            trace.timings_ms = timings
            trace.route = "abstain"
            trace.answer = Answer(text="", abstained=True, model=self.generator.name)
            trace.meta["abstain_reason"] = f"generation failed: {exc}"
            return trace
        timings["generate_ms"] = (time.perf_counter() - started) * 1000.0
        trace.timings_ms = timings

        if result.abstained:
            trace.route = "abstain"
            trace.answer = Answer(
                text="",
                citations=_to_citations(result.citations),
                abstained=True,
                model=result.model,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                cost_usd=result.cost_usd,
            )
            trace.meta["abstain_reason"] = "generator reported insufficient evidence"
            return trace

        supported = [c for c in result.citations if c.supported]
        if not supported:
            trace.route = "abstain"
            trace.answer = Answer(
                text="",
                citations=_to_citations(result.citations),
                abstained=True,
                model=result.model,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                cost_usd=result.cost_usd,
            )
            trace.meta["abstain_reason"] = "no sentence passed citation validation"
            return trace

        if self.config.drop_unsupported:
            final_text = " ".join(f"{c.sentence} [{c.chunk_ids[0]}]" for c in supported)
        else:
            final_text = result.text
        trace.route = "retrieve"
        trace.answer = Answer(
            text=final_text,
            citations=_to_citations(result.citations),
            abstained=False,
            model=result.model,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cost_usd=result.cost_usd,
        )
        return trace

    def _generate(self, query: str, evidence: list[Chunk]) -> GenerationResult:
        raw = self.generator.generate(query, evidence)
        if contains_abstention(raw.text):
            return GenerationResult(
                text="",
                citations=[],
                abstained=True,
                model=raw.model,
                prompt_tokens=raw.prompt_tokens,
                completion_tokens=raw.completion_tokens,
                cost_usd=raw.cost_usd,
            )
        chunks_by_id = {chunk.chunk_id: chunk for chunk in evidence}
        validated = validate_citations(
            parse_cited_sentences(raw.text),
            chunks_by_id,
            threshold=self.config.containment_threshold,
        )
        return GenerationResult(
            text=raw.text,
            citations=validated,
            abstained=False,
            model=raw.model,
            prompt_tokens=raw.prompt_tokens,
            completion_tokens=raw.completion_tokens,
            cost_usd=raw.cost_usd,
        )
