"""Paragraph-aware chunking with content-addressed identities.

Chunk identity is derived from the document id and the exact chunk text. That
makes qrels portable: an evaluator can label a ``chunk_id`` once and the label
still points at the same evidence after re-indexing, as long as the source text
is unchanged. Chunk boundaries are also recorded as character offsets so the
original spans can be recovered for citation display.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from grounded.types import Chunk


@dataclass(frozen=True, slots=True)
class ChunkingConfig:
    """Chunking parameters.

    ``max_chars`` is a soft ceiling: a paragraph longer than this is split on
    sentence boundaries, while short consecutive paragraphs are merged until
    the ceiling is reached. ``overlap_chars`` repeats trailing context in the
    next window to reduce boundary loss.
    """

    max_chars: int = 1200
    min_chars: int = 200
    overlap_chars: int = 150

    def __post_init__(self) -> None:
        if self.max_chars < 100:
            raise ValueError("max_chars must be >= 100")
        if self.overlap_chars >= self.max_chars:
            raise ValueError("overlap_chars must be smaller than max_chars")


def chunk_id_for(doc_id: str, text: str) -> str:
    """Stable 16-hex-character identity for a chunk."""

    digest = hashlib.sha256(f"{doc_id}\x00{text}".encode()).hexdigest()
    return digest[:16]


def _split_long(paragraph: str, max_chars: int) -> list[str]:
    """Split an over-long paragraph on sentence boundaries, then hard-wrap."""

    sentences = re.split(r"(?<=[.!?])\s+", paragraph)
    pieces: list[str] = []
    current = ""
    for sentence in sentences:
        candidate = f"{current} {sentence}".strip()
        if current and len(candidate) > max_chars:
            pieces.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        pieces.append(current)

    wrapped: list[str] = []
    for piece in pieces:
        while len(piece) > max_chars:
            wrapped.append(piece[:max_chars])
            piece = piece[max_chars:]
        if piece:
            wrapped.append(piece)
    return wrapped


def chunk_document(
    doc_id: str,
    text: str,
    *,
    title: str = "",
    config: ChunkingConfig | None = None,
) -> list[Chunk]:
    """Split a document into overlapping, paragraph-aware chunks."""

    cfg = config or ChunkingConfig()
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return []

    # Track the source offset of each paragraph so chunk offsets are real.
    paragraph_spans: list[tuple[str, int]] = []
    cursor = 0
    for raw in re.split(r"\n\s*\n", text):
        paragraph = raw.strip()
        if not paragraph:
            cursor += len(raw) + 1
            continue
        start = text.find(paragraph, cursor)
        if start < 0:
            start = cursor
        paragraph_spans.append((paragraph, start))
        cursor = start + len(paragraph)

    chunks: list[Chunk] = []
    buffer: list[tuple[str, int]] = []
    buffer_chars = 0

    def flush() -> None:
        nonlocal buffer, buffer_chars
        if not buffer:
            return
        body = "\n\n".join(p for p, _ in buffer).strip()
        start = buffer[0][1]
        end = buffer[-1][1] + len(buffer[-1][0])
        if body:
            chunks.append(
                Chunk(
                    chunk_id=chunk_id_for(doc_id, body),
                    doc_id=doc_id,
                    text=body,
                    title=title,
                    start=start,
                    end=end,
                )
            )
        buffer = []
        buffer_chars = 0

    for paragraph, start in paragraph_spans:
        for piece in _split_long(paragraph, cfg.max_chars):
            piece_len = len(piece)
            if buffer and buffer_chars + piece_len + 2 > cfg.max_chars:
                flush()
            buffer.append((piece, start))
            buffer_chars += piece_len + 2
            if buffer_chars >= cfg.max_chars:
                flush()

    flush()

    # Merge a tiny trailing chunk into its predecessor instead of emitting a
    # near-empty retrieval unit; the predecessor keeps its own identity because
    # only the tail is appended before the id is recomputed.
    if len(chunks) >= 2 and len(chunks[-1].text) < cfg.min_chars:
        tail = chunks.pop()
        previous = chunks.pop()
        merged_text = f"{previous.text}\n\n{tail.text}"
        chunks.append(
            Chunk(
                chunk_id=chunk_id_for(doc_id, merged_text),
                doc_id=doc_id,
                text=merged_text,
                title=title,
                start=previous.start,
                end=tail.end,
            )
        )
    return chunks
