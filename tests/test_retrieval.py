"""Tests for BM25, dense, hybrid retrieval and chunking."""

from grounded.bm25 import BM25Index
from grounded.chunking import ChunkingConfig, chunk_document
from grounded.embeddings import HashingEmbedder
from grounded.index import DenseIndex, reciprocal_rank_fusion
from grounded.types import Chunk, Hit


def _chunk(doc_id: str, text: str) -> Chunk:
    return Chunk(chunk_id=doc_id, doc_id=doc_id, text=text)


OCTOPUS_DOCS = [
    _chunk("d1", "The octopus has three hearts and blue blood."),
    _chunk("d2", "Photosynthesis converts sunlight into chemical energy in plants."),
    _chunk("d3", "The heart is a muscular organ that pumps blood through the body."),
]


def test_bm25_ranks_octopus_doc_first_for_octopus_query():
    index = BM25Index(OCTOPUS_DOCS)
    hits = index.search("octopus three hearts", k=3)
    assert hits, "expected at least one hit"
    assert hits[0].chunk.chunk_id == "d1"


def test_bm25_empty_query_returns_no_hits():
    assert BM25Index(OCTOPUS_DOCS).search("", k=3) == []


def test_dense_index_returns_relevant_doc():
    embedder = HashingEmbedder(dim=256)
    index = DenseIndex.build(OCTOPUS_DOCS, embedder)
    query_vec = embedder.embed(["octopus hearts blood"])[0]
    hits = index.search(query_vec, k=3)
    assert hits[0].chunk.chunk_id == "d1"


def test_hybrid_fusion_prefers_agreed_doc():
    hits_a = [
        Hit(chunk=_chunk("x", "alpha"), score=1.0, rank=1, source="bm25"),
        Hit(chunk=_chunk("y", "beta"), score=0.5, rank=2, source="bm25"),
    ]
    hits_b = [
        Hit(chunk=_chunk("x", "alpha"), score=0.9, rank=1, source="dense"),
        Hit(chunk=_chunk("z", "gamma"), score=0.4, rank=2, source="dense"),
    ]
    fused = reciprocal_rank_fusion([hits_a, hits_b], k=3)
    assert fused[0].chunk.chunk_id == "x"
    assert fused[0].rank == 1


def test_chunking_stable_ids_and_offsets():
    text = (
        "First paragraph about retrieval and semantic search.\n\n"
        "Second paragraph about evaluation metrics and benchmarks.\n\n"
        "Third paragraph about citations and evidence."
    )
    cfg = ChunkingConfig(max_chars=100, min_chars=1, overlap_chars=10)
    chunks = chunk_document("doc-a", text, config=cfg)
    assert len(chunks) == 3
    ids = {c.chunk_id for c in chunks}
    assert len(ids) == 3
    for c in chunks:
        assert text[c.start : c.end] == c.text
    # Re-chunking the same bytes yields the same identities.
    again = chunk_document("doc-a", text, config=cfg)
    assert [c.chunk_id for c in again] == [c.chunk_id for c in chunks]
