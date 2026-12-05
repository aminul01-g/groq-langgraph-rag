"""Dense and hybrid retrieval.

The dense index is a normalised matrix with an exact cosine search: at the
corpus sizes this project targets (thousands to low millions of chunks) an
exact NumPy/BLAS search is both faster and easier to reason about than an ANN
index, and it removes a whole class of "approximate recall" confounds from the
benchmark. The interface is the seam where an ANN backend can be added later.

Hybrid retrieval fuses ranked lists with Reciprocal Rank Fusion (RRF), which
needs no score calibration between lexical and dense systems.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from grounded.embeddings import Embedder
from grounded.types import Chunk, Hit


class DenseIndex:
    """Exact cosine-similarity index over normalised embeddings."""

    def __init__(
        self,
        chunks: Sequence[Chunk],
        vectors: np.ndarray,
        *,
        embedder_name: str = "",
    ) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have the same length")
        if vectors.ndim != 2:
            raise ValueError("vectors must be a 2-D matrix")
        self.chunks = list(chunks)
        self.vectors = np.asarray(vectors, dtype=np.float32)
        self.embedder_name = embedder_name

    @classmethod
    def build(cls, chunks: Sequence[Chunk], embedder: Embedder) -> DenseIndex:
        vectors = embedder.embed([chunk.text for chunk in chunks])
        return cls(chunks, vectors, embedder_name=embedder.name)

    @property
    def dim(self) -> int:
        return int(self.vectors.shape[1])

    def search(self, query_vector: np.ndarray, k: int = 10) -> list[Hit]:
        if k <= 0:
            return []
        query = np.asarray(query_vector, dtype=np.float32).reshape(-1)
        if query.shape[0] != self.dim:
            raise ValueError(f"query has dimension {query.shape[0]}, index has {self.dim}")
        norm = float(np.linalg.norm(query))
        if norm:
            query = query / norm
        scores = self.vectors @ query
        k = min(k, len(scores))
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.argsort(-scores[top])]
        return [
            Hit(
                chunk=self.chunks[int(row)],
                score=float(scores[int(row)]),
                rank=rank,
                source="dense",
            )
            for rank, row in enumerate(top, start=1)
        ]

    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        np.save(directory / "vectors.npy", self.vectors)
        with (directory / "chunks.jsonl").open("w", encoding="utf-8") as handle:
            for chunk in self.chunks:
                handle.write(_chunk_json(chunk) + "\n")
        (directory / "meta.txt").write_text(
            f"embedder={self.embedder_name}\ncount={len(self.chunks)}\n", encoding="utf-8"
        )

    @classmethod
    def load(cls, directory: Path, *, embedder_name: str = "") -> DenseIndex:
        vectors = np.load(directory / "vectors.npy")
        chunks: list[Chunk] = []
        with (directory / "chunks.jsonl").open(encoding="utf-8") as handle:
            for line in handle:
                import json

                chunks.append(Chunk(**json.loads(line)))
        return cls(chunks, vectors, embedder_name=embedder_name)


def _chunk_json(chunk: Chunk) -> str:
    import json

    return json.dumps(chunk.as_dict(), ensure_ascii=False)


@dataclass(frozen=True)
class FusionConfig:
    """RRF parameters.

    ``candidates`` is how deep each retriever is asked to go before fusion;
    ``rrf_k`` is the rank constant (60 is the value from the original RRF
    paper and is kept fixed rather than tuned on the test set).
    """

    rrf_k: int = 60
    candidates: int = 100


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[Hit]],
    *,
    k: int = 10,
    config: FusionConfig | None = None,
) -> list[Hit]:
    """Fuse ranked lists with RRF: ``sum(1 / (rrf_k + rank))``."""

    cfg = config or FusionConfig()
    if not rankings:
        return []
    scores: dict[str, float] = {}
    chunks: dict[str, Chunk] = {}
    for hits in rankings:
        for hit in hits:
            key = hit.chunk.chunk_id
            chunks[key] = hit.chunk
            scores[key] = scores.get(key, 0.0) + 1.0 / (cfg.rrf_k + hit.rank)
    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)[: max(k, 0)]
    return [
        Hit(chunk=chunks[key], score=score, rank=rank, source="hybrid")
        for rank, (key, score) in enumerate(ordered, start=1)
    ]
