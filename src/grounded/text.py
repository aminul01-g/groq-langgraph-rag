"""Deterministic text utilities.

Kept dependency-free on purpose: the benchmark must run from a fresh clone with
only the pinned runtime dependencies, and every preprocessing decision that can
change a metric is visible in this file.
"""

from __future__ import annotations

import re

_WORD = re.compile(r"[a-z0-9]+(?:[-_'][a-z0-9]+)*")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")

# A small, explicit stop list. Scientific text keeps most content words; these
# are function words that only add noise to lexical scoring.
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "being",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "may",
        "might",
        "more",
        "most",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "over",
        "said",
        "should",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "to",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
    ]
)


def tokenize(text: str, *, remove_stopwords: bool = True) -> list[str]:
    """Lowercase word tokenizer used by BM25 and lexical overlap metrics."""

    tokens = _WORD.findall(text.lower())
    if remove_stopwords:
        return [t for t in tokens if t not in STOPWORDS]
    return tokens


def split_sentences(text: str) -> list[str]:
    """Split prose into sentences without a heavyweight NLP dependency.

    The regex only splits on terminal punctuation followed by whitespace and an
    uppercase/digit/quote character, which avoids the common ``e.g.`` breakage.
    Empty fragments are dropped. This is deliberately simple; citation
    validation compares the quoted span against the evidence text, so a
    sentence boundary error degrades a citation, never silently invents one.
    """

    text = " ".join(text.split())
    if not text:
        return []
    parts = _SENTENCE_END.split(text)
    return [p.strip() for p in parts if p.strip()]


def normalize_ws(text: str) -> str:
    """Collapse all whitespace so substring checks are layout-independent."""

    return " ".join(text.split()).lower()
