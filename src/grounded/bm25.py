"""BM25 lexical retrieval.

A compact Okapi BM25 implementation over an inverted index. It is deliberately
dependency-free and unit-tested against hand-computed scores, because a lexical
baseline that disagrees with the standard formula is not a baseline.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from grounded.text import tokenize
from grounded.types import Chunk, Hit


@dataclass
class BM25Config:
    k1: float = 1.5
    b: float = 0.75


class BM25Index:
    """Inverted-index BM25 over a fixed list of chunks."""

    def __init__(self, chunks: list[Chunk], config: BM25Config | None = None) -> None:
        if not chunks:
            raise ValueError("BM25Index requires at least one chunk")
        self.chunks = chunks
        self.config = config or BM25Config()

        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        doc_lengths = np.zeros(len(chunks), dtype=np.float64)
        for row, chunk in enumerate(chunks):
            tokens = tokenize(chunk.text)
            counts = Counter(tokens)
            doc_lengths[row] = len(tokens)
            for term, tf in counts.items():
                self.postings[term].append((row, tf))

        self.doc_lengths = doc_lengths
        self.avgdl = float(doc_lengths.mean()) if len(chunks) else 0.0
        n_docs = len(chunks)
        self.idf: dict[str, float] = {
            term: math.log(1.0 + (n_docs - len(postings) + 0.5) / (len(postings) + 0.5))
            for term, postings in self.postings.items()
        }

    def score(self, query: str) -> np.ndarray:
        scores = np.zeros(len(self.chunks), dtype=np.float64)
        k1, b = self.config.k1, self.config.b
        for term in set(tokenize(query)):
            postings = self.postings.get(term)
            if not postings:
                continue
            idf = self.idf[term]
            for row, tf in postings:
                length_norm = k1 * (1.0 - b + b * self.doc_lengths[row] / self.avgdl)
                scores[row] += idf * (tf * (k1 + 1.0)) / (tf + length_norm)
        return scores

    def search(self, query: str, k: int = 10) -> list[Hit]:
        if k <= 0:
            return []
        scores = self.score(query)
        k = min(k, len(scores))
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.argsort(-scores[top])]
        return [
            Hit(
                chunk=self.chunks[int(row)], score=float(scores[int(row)]), rank=rank, source="bm25"
            )
            for rank, row in enumerate(top, start=1)
            if scores[int(row)] > 0
        ]
