"""Evidence mapping: cluster retrieved passages and surface disagreement.

Retrieval answers "which passages are relevant". This module answers the next
question: *what do those passages actually claim, and where do they conflict?*

The pipeline is deterministic and auditable:

1. split each retrieved chunk into sentences with exact character offsets;
2. keep sentence-level claims (enough content words to assert something);
3. extract polarity (negation), numbers and key tokens per claim;
4. compare every claim pair by weighted token overlap;
5. label pairs as supporting, contradicting (opposite polarity or conflicting
   numbers) or merely related;
6. group overlapping claims into clusters so a reader sees the debate per
   topic instead of a flat list.

No model is required. An LLM can later summarise the map, but the map itself
is reproducible and every claim points back to ``chunk_id[start:end]``.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from grounded.text import tokenize
from grounded.types import Chunk, Hit

MIN_CLAIM_TOKENS = 4
MAX_CLAIMS_DEFAULT = 200
RELATED_THRESHOLD = 0.20
SUPPORT_THRESHOLD = 0.45
MIN_SHARED_TOKENS = 2

_NEGATIONS = frozenset(
    {
        "not",
        "no",
        "never",
        "without",
        "cannot",
        "none",
        "neither",
        "nor",
        "failed",
        "fails",
        "unable",
    }
)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_YEAR = re.compile(r"\b(19|20)\d{2}\b")
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")

RELATION_SUPPORTS = "supports"
RELATION_CONTRADICTS = "contradicts"
RELATION_RELATED = "related"


@dataclass(frozen=True)
class Claim:
    """One assertive sentence with verifiable provenance."""

    text: str
    doc_id: str
    chunk_id: str
    start: int
    end: int
    polarity: int
    numbers: tuple[float, ...]
    years: tuple[int, ...]
    tokens: frozenset[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "docId": self.doc_id,
            "chunkId": self.chunk_id,
            "start": self.start,
            "end": self.end,
            "polarity": self.polarity,
            "numbers": list(self.numbers),
        }


@dataclass(frozen=True)
class ClaimLink:
    left: int
    right: int
    relation: str
    overlap: float
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "left": self.left,
            "right": self.right,
            "relation": self.relation,
            "overlap": round(self.overlap, 4),
            "reasons": list(self.reasons),
        }


@dataclass
class EvidenceCluster:
    label: str
    claim_indices: list[int] = field(default_factory=list)
    links: list[ClaimLink] = field(default_factory=list)

    @property
    def has_conflict(self) -> bool:
        return any(link.relation == RELATION_CONTRADICTS for link in self.links)

    def to_dict(self) -> dict[str, Any]:
        stance = Counter(link.relation for link in self.links)
        return {
            "label": self.label,
            "claims": self.claim_indices,
            "hasConflict": self.has_conflict,
            "links": [link.to_dict() for link in self.links],
            "stanceCounts": dict(stance),
        }


@dataclass
class EvidenceMap:
    query: str
    claims: list[Claim] = field(default_factory=list)
    links: list[ClaimLink] = field(default_factory=list)
    clusters: list[EvidenceCluster] = field(default_factory=list)
    truncated: bool = False

    @property
    def conflicts(self) -> int:
        return sum(1 for link in self.links if link.relation == RELATION_CONTRADICTS)

    def stats(self) -> dict[str, int]:
        return {
            "claims": len(self.claims),
            "links": len(self.links),
            "supports": sum(1 for link in self.links if link.relation == RELATION_SUPPORTS),
            "contradictions": self.conflicts,
            "related": sum(1 for link in self.links if link.relation == RELATION_RELATED),
            "clusters": len(self.clusters),
            "conflictingClusters": sum(1 for cluster in self.clusters if cluster.has_conflict),
            "documents": len({claim.doc_id for claim in self.claims}),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "claims": [claim.to_dict() for claim in self.claims],
            "links": [link.to_dict() for link in self.links],
            "clusters": [cluster.to_dict() for cluster in self.clusters],
            "stats": self.stats(),
            "truncated": self.truncated,
        }


def _line_spans(text: str) -> list[tuple[int, int]]:
    """Content spans of each line, keeping offsets into the original text."""
    spans: list[tuple[int, int]] = []
    cursor = 0
    for line in text.splitlines(keepends=True):
        end = cursor + len(line.rstrip("\r\n"))
        spans.append((cursor, end))
        cursor += len(line)
    if cursor < len(text):  # final line without a newline
        spans.append((cursor, len(text)))
    return spans


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """Sentence boundaries as offsets into the *original* text.

    Line boundaries are honoured as well as sentence punctuation: markdown
    headings and list items rarely end with a period, and merging a heading
    into the paragraph below it produces a nonsense "claim".
    """
    spans: list[tuple[int, int]] = []
    for line_start, line_end in _line_spans(text):
        segment = text[line_start:line_end]
        cursor = 0
        for match in _SENTENCE_BOUNDARY.finditer(segment):
            spans.append((line_start + cursor, line_start + match.start()))
            cursor = match.end()
        spans.append((line_start + cursor, line_end))
    trimmed: list[tuple[int, int]] = []
    for start, end in spans:
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if end > start:
            trimmed.append((start, end))
    return trimmed


def _polarity(tokens: list[str]) -> int:
    negatives = sum(1 for token in tokens if token in _NEGATIONS or token.endswith("n't"))
    return -1 if negatives % 2 else 1


def _numbers(text: str) -> tuple[float, ...]:
    values: list[float] = []
    for raw in _NUMBER.findall(text):
        try:
            values.append(float(raw.replace(",", "")))
        except ValueError:
            continue
    return tuple(sorted(set(values)))


def _years(text: str) -> tuple[int, ...]:
    return tuple(sorted({int(match.group(0)) for match in _YEAR.finditer(text)}))


def claims_from_chunk(chunk: Chunk) -> list[Claim]:
    """Extract assertive, provenance-preserving claims from one chunk."""
    claims: list[Claim] = []
    for start, end in sentence_spans(chunk.text):
        sentence = chunk.text[start:end]
        tokens = tokenize(sentence)
        if len(tokens) < MIN_CLAIM_TOKENS:
            continue
        claims.append(
            Claim(
                text=sentence,
                doc_id=chunk.doc_id,
                chunk_id=chunk.chunk_id,
                start=start,
                end=end,
                polarity=_polarity(tokenize(sentence, remove_stopwords=False)),
                numbers=_numbers(sentence),
                years=_years(sentence),
                tokens=frozenset(tokens),
            )
        )
    return claims


def _jaccard(left: frozenset[str], right: frozenset[str]) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def _compare(left: Claim, right: Claim, left_index: int, right_index: int) -> ClaimLink | None:
    shared = left.tokens & right.tokens
    overlap = _jaccard(left.tokens, right.tokens)
    if len(shared) < MIN_SHARED_TOKENS or overlap < RELATED_THRESHOLD:
        return None

    reasons: list[str] = [f"{len(shared)} shared key terms, Jaccard {overlap:.2f}"]
    relation = RELATION_RELATED
    if left.polarity != right.polarity:
        relation = RELATION_CONTRADICTS
        reasons.append("opposite polarity (one claim is negated)")
    elif left.numbers and right.numbers and set(left.numbers) != set(right.numbers):
        relation = RELATION_CONTRADICTS
        reasons.append(
            "conflicting numeric values "
            f"({', '.join(map(str, left.numbers))} vs {', '.join(map(str, right.numbers))})"
        )
    elif overlap >= SUPPORT_THRESHOLD:
        relation = RELATION_SUPPORTS
        reasons.append("high lexical agreement with matching polarity")
    else:
        reasons.append("related topic, insufficient agreement to call support")

    if left.years and right.years and left.years != right.years:
        reasons.append(
            f"different publication years ({min(left.years)} vs {min(right.years)}); "
            "the newer claim may supersede the older one"
        )
    return ClaimLink(
        left=left_index,
        right=right_index,
        relation=relation,
        overlap=overlap,
        reasons=tuple(reasons),
    )


def _cluster(claims: list[Claim], links: list[ClaimLink]) -> list[EvidenceCluster]:
    parent = list(range(len(claims)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(a: int, b: int) -> None:
        root_a, root_b = find(a), find(b)
        if root_a != root_b:
            parent[max(root_a, root_b)] = min(root_a, root_b)

    for link in links:
        union(link.left, link.right)

    groups: dict[int, list[int]] = {}
    for index in range(len(claims)):
        groups.setdefault(find(index), []).append(index)

    links_by_root: dict[int, list[ClaimLink]] = {}
    for link in links:
        links_by_root.setdefault(find(link.left), []).append(link)

    clusters: list[EvidenceCluster] = []
    for root, members in sorted(groups.items()):
        counter: Counter[str] = Counter()
        for index in members:
            counter.update(claims[index].tokens)
        label = " · ".join(term for term, _ in counter.most_common(3)) or "misc"
        clusters.append(
            EvidenceCluster(
                label=label, claim_indices=sorted(members), links=links_by_root.get(root, [])
            )
        )
    clusters.sort(key=lambda cluster: (-len(cluster.claim_indices), cluster.label))
    return clusters


def build_evidence_map(
    query: str, hits: list[Hit], *, max_claims: int = MAX_CLAIMS_DEFAULT
) -> EvidenceMap:
    """Build a claim graph from retrieved chunks.

    Claims beyond *max_claims* are dropped and the map is marked truncated, so
    latency stays bounded on large retrievals.
    """
    result = EvidenceMap(query=query)
    for hit in hits:
        for claim in claims_from_chunk(hit.chunk):
            if len(result.claims) >= max_claims:
                result.truncated = True
                break
            result.claims.append(claim)
        if result.truncated:
            break

    for left in range(len(result.claims)):
        for right in range(left + 1, len(result.claims)):
            link = _compare(result.claims[left], result.claims[right], left, right)
            if link is not None:
                result.links.append(link)
    result.links.sort(key=lambda link: (-link.overlap, link.left, link.right))
    result.clusters = _cluster(result.claims, result.links)
    return result
