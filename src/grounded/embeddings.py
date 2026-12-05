"""Embedding providers behind a tiny protocol.

The production path uses a local ONNX model (``BAAI/bge-small-en-v1.5`` via
fastembed) so that indexing and evaluation do not depend on a hosted vector
database or an API key. ``HashingEmbedder`` is a deterministic, offline
stand-in used by tests: it exercises the retrieval code path with real vectors
but is never presented as a semantic model.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Protocol

import numpy as np


class Embedder(Protocol):
    """Minimal interface required by the dense index."""

    @property
    def name(self) -> str: ...

    @property
    def dim(self) -> int: ...

    def embed(self, texts: Sequence[str], *, batch_size: int = 32) -> np.ndarray:
        """Return an ``(n, dim)`` float32 matrix of L2-normalised vectors."""
        ...


class HashingEmbedder:
    """Deterministic bag-of-tokens hashing embedder (tests and smoke runs only).

    Not a semantic model. It exists so the retrieval contract can be tested
    without downloading weights; any benchmark number produced with it is a
    property of the harness, not of an embedding model.
    """

    name = "hashing-test-only"

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    def embed(self, texts: Sequence[str], *, batch_size: int = 32) -> np.ndarray:
        from grounded.text import tokenize

        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for token in tokenize(text):
                digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
                index = int.from_bytes(digest, "big") % self.dim
                sign = 1.0 if digest[0] & 1 else -1.0
                out[row, index] += sign
            norm = float(np.linalg.norm(out[row]))
            if norm:
                out[row] /= norm
        return out


class FastEmbedEmbedder:
    """Local ONNX embedding model, loaded lazily and cached in-process."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-en-v1.5",
        *,
        cache_dir: str | None = None,
    ) -> None:
        self.name = model_name
        self.cache_dir = cache_dir
        self._model: object | None = None
        self._dim: int | None = None

    def _load(self) -> object:
        if self._model is None:
            from fastembed import TextEmbedding

            if self.cache_dir:
                self._model = TextEmbedding(
                    model_name=self.name, cache_dir=self.cache_dir
                )
            else:
                self._model = TextEmbedding(model_name=self.name)
        return self._model

    @property
    def dim(self) -> int:
        if self._dim is None:
            vector = next(iter(self._load().embed(["dimension probe"])))  # type: ignore[attr-defined]
            self._dim = len(vector)
        return self._dim

    def embed(self, texts: Sequence[str], *, batch_size: int = 32) -> np.ndarray:
        model = self._load()
        vectors = list(model.embed(list(texts), batch_size=batch_size))  # type: ignore[attr-defined]
        matrix: np.ndarray = np.asarray(vectors, dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        result: np.ndarray = np.asarray(matrix / norms, dtype=np.float32)
        return result
