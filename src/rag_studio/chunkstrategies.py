"""Configurable chunking strategies built on/around the grounded chunker.

Strategies: ``grounded`` (default; the frozen paragraph-aware chunker),
``recursive``, ``fixed``, ``sentence``, ``semantic``, ``markdown``,
``structure`` (per section/page), and ``parent_child`` (large parents with
small embedded children). Every draft carries page/section/offset provenance.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from grounded.chunking import ChunkingConfig, chunk_document
from grounded.text import split_sentences
from rag_studio.parsers import ParsedDocument, Section


@dataclass
class ChunkDraft:
    text: str
    title: str = ""
    page: int | None = None
    section: str = ""
    start: int = 0
    end: int = 0
    kind: str = "chunk"  # chunk|parent
    parent_text: str | None = None
    parent_index: int | None = None


STRATEGIES = [
    "grounded",
    "recursive",
    "fixed",
    "sentence",
    "semantic",
    "markdown",
    "structure",
    "parent_child",
]


def _config(cfg: dict) -> dict:
    return {
        "chunk_size": int(cfg.get("chunk_size", cfg.get("max_chars", 1200))),
        "chunk_overlap": int(cfg.get("chunk_overlap", cfg.get("overlap_chars", 150))),
        "min_chars": int(cfg.get("min_chars", 100)),
    }


def _find_offsets(full_text: str, pieces: Sequence[str]) -> list[tuple[int, int]]:
    offsets = []
    cursor = 0
    for piece in pieces:
        idx = full_text.find(piece, cursor)
        if idx < 0:
            idx = full_text.find(piece)
        if idx < 0:
            offsets.append((cursor, cursor + len(piece)))
        else:
            offsets.append((idx, idx + len(piece)))
            cursor = idx + len(piece)
    return offsets


def _window_split(text: str, size: int, overlap: int) -> list[str]:
    if size <= 0:
        raise ValueError("chunk_size must be positive")
    step = max(1, size - overlap)
    out = []
    start = 0
    while start < len(text):
        out.append(text[start : start + size].strip())
        if start + size >= len(text):
            break
        start += step
    return [p for p in out if p]


_SEPARATORS = ["\n\n", "\n", ". ", " ", ""]


def _recursive_split(
    text: str, size: int, overlap: int, separators: list[str] | None = None
) -> list[str]:
    seps = separators or _SEPARATORS
    if len(text) <= size:
        return [text] if text.strip() else []
    sep = ""
    rest: list[str] = []
    for i, candidate in enumerate(seps):
        if candidate == "" or candidate in text:
            sep = candidate
            rest = seps[i + 1 :]
            break
    if sep == "":
        return _window_split(text, size, overlap)
    parts = text.split(sep)
    pieces: list[str] = []
    buffer = ""
    for part in parts:
        if len(part) > size:
            if buffer.strip():
                pieces.append(buffer.strip())
                buffer = ""
            pieces.extend(_recursive_split(part, size, overlap, rest or [""]))
            continue
        candidate = f"{buffer}{sep}{part}" if buffer else part
        if len(candidate) > size and buffer.strip():
            pieces.append(buffer.strip())
            tail = buffer[-overlap:] if overlap else ""
            buffer = f"{tail}{sep}{part}" if tail else part
        else:
            buffer = candidate
    if buffer.strip():
        pieces.append(buffer.strip())
    return pieces


def _grounded_for_section(section: Section, doc_id: str, cfg: dict) -> list[ChunkDraft]:
    text = section.text
    if not text.strip():
        return []
    max_chars = max(100, cfg["chunk_size"])
    overlap = min(cfg["chunk_overlap"], max_chars - 1)
    gcfg = ChunkingConfig(
        max_chars=max_chars,
        min_chars=min(cfg["min_chars"], max_chars // 2),
        overlap_chars=max(0, overlap),
    )
    chunks = chunk_document(doc_id, text, title=section.title, config=gcfg)
    drafts = []
    for chunk in chunks:
        drafts.append(
            ChunkDraft(
                text=chunk.text,
                title=chunk.title or section.title,
                page=section.page,
                section=section.heading or section.title,
                start=chunk.start,
                end=chunk.end,
            )
        )
    return drafts


def _semantic_sections(
    text: str, cfg: dict, embed_fn: Callable[[list[str]], list[list[float]]] | None
) -> list[str]:
    sentences = [s.strip() for s in split_sentences(text) if s.strip()]
    if not sentences or embed_fn is None:
        return _recursive_split(text, cfg["chunk_size"], cfg["chunk_overlap"])
    vectors = embed_fn(sentences)
    threshold = float(cfg.get("semantic_threshold", 0.65))

    def cosine(a, b):
        import math

        dot = sum(x * y for x, y in zip(a, b, strict=True))
        na = math.sqrt(sum(x * x for x in a)) or 1.0
        nb = math.sqrt(sum(y * y for y in b)) or 1.0
        return dot / (na * nb)

    groups: list[list[str]] = [[sentences[0]]]
    current_chars = len(sentences[0])
    for idx in range(1, len(sentences)):
        similar = cosine(vectors[idx - 1], vectors[idx]) >= threshold
        if similar and current_chars + len(sentences[idx]) <= cfg["chunk_size"] * 2:
            groups[-1].append(sentences[idx])
            current_chars += len(sentences[idx])
        else:
            groups.append([sentences[idx]])
            current_chars = len(sentences[idx])
    pieces = [" ".join(g) for g in groups]
    # Hard-bound oversized semantic groups with the recursive splitter.
    out = []
    for piece in pieces:
        if len(piece) > cfg["chunk_size"]:
            out.extend(_recursive_split(piece, cfg["chunk_size"], cfg["chunk_overlap"]))
        else:
            out.append(piece)
    return out


def chunk_parsed(
    parsed: ParsedDocument,
    *,
    doc_id: str,
    strategy: str,
    config: dict,
    embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
) -> list[ChunkDraft]:
    cfg = _config(config)
    strategy = (strategy or "grounded").lower()
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown chunking strategy: {strategy}")
    drafts: list[ChunkDraft] = []

    if strategy == "parent_child":
        parent_size = int(config.get("parent_chunk_size", 3000))
        parent_cfg = {
            **cfg,
            "chunk_size": parent_size,
            "chunk_overlap": int(config.get("parent_overlap", 200)),
        }
        parents = chunk_parsed(parsed, doc_id=doc_id, strategy="grounded", config=parent_cfg)
        for p_idx, parent in enumerate(parents):
            drafts.append(
                ChunkDraft(
                    text=parent.text,
                    title=parent.title,
                    page=parent.page,
                    section=parent.section,
                    start=parent.start,
                    end=parent.end,
                    kind="parent",
                )
            )
            child_parsed_text = parent.text
            children = _recursive_split(child_parsed_text, cfg["chunk_size"], cfg["chunk_overlap"])
            offsets = _find_offsets(child_parsed_text, children)
            for child_text, (start, end) in zip(children, offsets, strict=True):
                if len(child_text) < cfg["min_chars"] and len(children) > 1:
                    continue
                drafts.append(
                    ChunkDraft(
                        text=child_text.strip(),
                        title=parent.title,
                        page=parent.page,
                        section=parent.section,
                        start=parent.start + start,
                        end=parent.start + end,
                        kind="chunk",
                        parent_text=parent.text,
                        parent_index=p_idx,
                    )
                )
        return [d for d in drafts if d.text.strip()]

    for section in parsed.sections:
        text = section.text.strip()
        if not text:
            continue
        section_drafts: list[ChunkDraft] = []
        if strategy == "grounded":
            section_drafts = _grounded_for_section(section, doc_id, cfg)
        elif strategy == "structure":
            # One chunk per section, hard-split only if enormous.
            pieces = (
                _recursive_split(text, max(cfg["chunk_size"] * 4, 4000), 0)
                if len(text) > cfg["chunk_size"] * 4
                else [text]
            )
            offsets = _find_offsets(text, pieces)
            section_drafts = [
                ChunkDraft(
                    text=p.strip(),
                    title=section.title,
                    page=section.page,
                    section=section.heading or section.title,
                    start=s,
                    end=e,
                )
                for p, (s, e) in zip(pieces, offsets, strict=True)
                if p.strip()
            ]
        elif strategy == "markdown":
            chunks_md = re.split(r"(?m)(?=^#{1,6}\s+)", text)
            pieces: list[str] = []
            for part in chunks_md:
                if len(part) > cfg["chunk_size"]:
                    pieces.extend(_recursive_split(part, cfg["chunk_size"], cfg["chunk_overlap"]))
                elif part.strip():
                    pieces.append(part.strip())
            offsets = _find_offsets(text, pieces)
            section_drafts = []
            for piece, (s, e) in zip(pieces, offsets, strict=True):
                heading = ""
                match = re.search(r"(?m)^#{1,6}\s+(.+)$", piece)
                if match:
                    heading = match.group(1).strip()
                section_drafts.append(
                    ChunkDraft(
                        text=piece,
                        title=section.title,
                        page=section.page,
                        section=heading or section.heading or section.title,
                        start=s,
                        end=e,
                    )
                )
        elif strategy == "fixed":
            pieces = _window_split(text, cfg["chunk_size"], cfg["chunk_overlap"])
            offsets = _find_offsets(text, pieces)
            section_drafts = [
                ChunkDraft(
                    text=p,
                    title=section.title,
                    page=section.page,
                    section=section.heading or section.title,
                    start=s,
                    end=e,
                )
                for p, (s, e) in zip(pieces, offsets, strict=True)
            ]
        elif strategy == "recursive":
            pieces = _recursive_split(text, cfg["chunk_size"], cfg["chunk_overlap"])
            offsets = _find_offsets(text, pieces)
            section_drafts = [
                ChunkDraft(
                    text=p,
                    title=section.title,
                    page=section.page,
                    section=section.heading or section.title,
                    start=s,
                    end=e,
                )
                for p, (s, e) in zip(pieces, offsets, strict=True)
                if p.strip()
            ]
        elif strategy == "sentence":
            sentences = [s.strip() for s in split_sentences(text) if s.strip()]
            pieces, buffer = [], ""
            for sentence in sentences:
                candidate = f"{buffer} {sentence}".strip()
                if buffer and len(candidate) > cfg["chunk_size"]:
                    pieces.append(buffer)
                    buffer = sentence
                else:
                    buffer = candidate
            if buffer:
                pieces.append(buffer)
            offsets = _find_offsets(text, pieces)
            section_drafts = [
                ChunkDraft(
                    text=p,
                    title=section.title,
                    page=section.page,
                    section=section.heading or section.title,
                    start=s,
                    end=e,
                )
                for p, (s, e) in zip(pieces, offsets, strict=True)
            ]
        elif strategy == "semantic":
            pieces = _semantic_sections(text, cfg, embed_fn)
            offsets = _find_offsets(text, pieces)
            section_drafts = [
                ChunkDraft(
                    text=p,
                    title=section.title,
                    page=section.page,
                    section=section.heading or section.title,
                    start=s,
                    end=e,
                )
                for p, (s, e) in zip(pieces, offsets, strict=True)
                if p.strip()
            ]
        drafts.extend(section_drafts)
    return [d for d in drafts if d.text.strip()]
