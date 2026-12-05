"""Grounded generation with mechanically validated citations.

The design rule (ADR-004): a sentence is only presented as supported when it
carries a citation to a retrieved chunk *and* its content words are largely
contained in that chunk's text. This is a lexical containment check, not a
semantic entailment proof — paraphrases can fail it, which is acceptable: the
validator is a floor against unsupported claims, not a grade of prose quality.

Two generators are provided:

- ``TemplateGenerator`` — a deterministic extractive baseline (no LLM). It
  quotes the most query-relevant sentence from the top chunks, each with its
  chunk citation. Used for offline demos and tests; never presented as an LLM.
- ``OpenAICompatibleGenerator`` — talks to any OpenAI-compatible chat endpoint
  (OpenRouter, Groq, local servers). The prompt requires chunk-ID citations or
  an explicit ``INSUFFICIENT_EVIDENCE`` refusal.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from grounded.text import normalize_ws, split_sentences, tokenize
from grounded.types import Chunk

INSUFFICIENT = "INSUFFICIENT_EVIDENCE"
_CITATION_RE = re.compile(r"\[([0-9a-f]{8,32})\]")
_CITATION_AFTER_PERIOD_RE = re.compile(r"([.!?])((?:\s*\[[0-9a-f]{8,32}\])+)")


@dataclass(frozen=True, slots=True)
class LLMResult:
    text: str
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0


class Generator(Protocol):
    """Produce a cited answer from retrieved evidence (or abstain)."""

    name: str

    def generate(self, query: str, evidence: Sequence[Chunk]) -> LLMResult: ...


@dataclass(frozen=True, slots=True)
class SentenceCitation:
    """One answer sentence, its cited chunks, and the validation verdict."""

    sentence: str
    chunk_ids: list[str]
    supported: bool
    containment: float = 0.0
    reason: str = ""


def content_word_containment(sentence: str, chunk_text: str) -> float:
    """Fraction of the sentence's content words present in the chunk text."""

    words = set(tokenize(sentence))
    if not words:
        return 0.0
    chunk_words = set(tokenize(chunk_text))
    return len(words & chunk_words) / len(words)


def parse_cited_sentences(text: str) -> list[SentenceCitation]:
    """Split an answer into sentences and extract ``[chunk_id]`` citations.

    Citations may appear either before the sentence-final punctuation
    (``S [id].``) or after it (``S. [id]``); both placements attach to the
    sentence they follow. This normalisation matters: with the after-period
    placement, a naive split attaches each citation to the *next* sentence,
    which silently breaks validation. Sentences with no citations are kept
    with an empty ``chunk_ids`` list so the validator can flag them; they are
    never silently dropped here.
    """

    normalized = _CITATION_AFTER_PERIOD_RE.sub(r"\2\1", text)
    citations: list[SentenceCitation] = []
    for sentence in split_sentences(normalized):
        ids = _CITATION_RE.findall(sentence)
        clean = _CITATION_RE.sub("", sentence).strip()
        if clean:
            citations.append(SentenceCitation(sentence=clean, chunk_ids=ids, supported=False))
    return citations


def validate_citations(
    parsed: Sequence[SentenceCitation],
    chunks_by_id: dict[str, Chunk],
    *,
    threshold: float = 0.55,
) -> list[SentenceCitation]:
    """Mark each sentence supported iff a cited chunk contains its content.

    A sentence is supported when at least one cited chunk exists in the
    retrieved evidence and its content-word containment meets ``threshold``.
    Fabricated chunk IDs, missing citations, and low containment all fail
    closed (``supported=False``) with a recorded reason.
    """

    validated: list[SentenceCitation] = []
    for item in parsed:
        if not item.chunk_ids:
            validated.append(SentenceCitation(item.sentence, [], False, 0.0, "no citation"))
            continue
        best = 0.0
        known: list[str] = []
        for chunk_id in item.chunk_ids:
            chunk = chunks_by_id.get(chunk_id)
            if chunk is None:
                continue
            known.append(chunk_id)
            best = max(best, content_word_containment(item.sentence, chunk.text))
        if not known:
            reason = "cited chunk not in retrieved evidence"
        elif best < threshold:
            reason = f"containment {best:.2f} below threshold {threshold:.2f}"
        else:
            reason = "supported"
        validated.append(
            SentenceCitation(
                sentence=item.sentence,
                chunk_ids=item.chunk_ids,
                supported=bool(known) and best >= threshold,
                containment=best,
                reason=reason,
            )
        )
    return validated


class TemplateGenerator:
    """Deterministic extractive generator (offline baseline, not an LLM)."""

    name = "template-extractive-v1"

    def __init__(self, *, sentences_per_chunk: int = 1, max_chunks: int = 3) -> None:
        self.sentences_per_chunk = sentences_per_chunk
        self.max_chunks = max_chunks

    def generate(self, query: str, evidence: Sequence[Chunk]) -> LLMResult:
        if not evidence:
            return LLMResult(text=INSUFFICIENT, model=self.name)
        query_words = set(tokenize(query))
        picked: list[str] = []
        for chunk in evidence[: self.max_chunks]:
            # Skip diagram/table debris: box-drawing characters and very long
            # fragments are not prose sentences worth quoting (the naive
            # splitter otherwise merges ASCII diagrams into one "sentence").
            sentences = [
                s
                for s in split_sentences(chunk.text)
                if len(s) <= 500 and not any(c in s for c in "─│┌┐└┘├┤┬┴┼┏┓┗┛━┃")
            ]
            if not sentences:
                continue
            best = max(
                sentences,
                key=lambda s: len(set(tokenize(s)) & query_words),
            )
            picked.append(f"{best} [{chunk.chunk_id}]")
        if not picked:
            return LLMResult(text=INSUFFICIENT, model=self.name)
        return LLMResult(text=" ".join(picked), model=self.name)


SYSTEM_PROMPT = (
    "You answer questions using ONLY the numbered evidence passages below. "
    "Every sentence you write must end with citations like [chunkid] referring "
    "to the evidence you used. Copy facts faithfully; do not add information "
    "that is not in the evidence. If the evidence does not answer the question, "
    "reply with exactly: INSUFFICIENT_EVIDENCE"
)


class OpenAICompatibleGenerator:
    """Chat-completions generator for any OpenAI-compatible endpoint."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_s: float = 60.0,
        price_per_1m_usd: float = 0.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key if api_key is not None else os.environ.get("LLM_API_KEY", "")
        self.timeout_s = timeout_s
        self.price_per_1m_usd = price_per_1m_usd
        self.name = f"openai-compatible:{model}"

    def generate(self, query: str, evidence: Sequence[Chunk]) -> LLMResult:
        if not evidence:
            return LLMResult(text=INSUFFICIENT, model=self.name)
        blocks = "\n\n".join(f"Evidence [{chunk.chunk_id}]:\n{chunk.text}" for chunk in evidence)
        payload = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Evidence:\n{blocks}\n\nQuestion: {query}",
                },
            ],
        }
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode(),
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}),
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
            body = json.loads(response.read().decode())
        text = body["choices"][0]["message"]["content"].strip()
        usage = body.get("usage") or {}
        total_tokens = int(usage.get("total_tokens", 0))
        cost = total_tokens / 1_000_000 * self.price_per_1m_usd
        return LLMResult(
            text=text,
            model=str(body.get("model", self.model)),
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            cost_usd=cost,
        )


def contains_abstention(text: str) -> bool:
    return normalize_ws(text).strip() == INSUFFICIENT.lower() or INSUFFICIENT in text


@dataclass
class GenerationResult:
    """Validated answer: supported sentences kept, verdicts recorded."""

    text: str
    citations: list[SentenceCitation] = field(default_factory=list)
    abstained: bool = False
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0

    @property
    def citation_precision(self) -> float:
        """Share of cited sentences that passed validation (0 if none cited)."""

        cited = [c for c in self.citations if c.chunk_ids]
        if not cited:
            return 0.0
        return sum(1 for c in cited if c.supported) / len(cited)

    @property
    def citation_coverage(self) -> float:
        """Share of all answer sentences that passed validation."""

        if not self.citations:
            return 0.0
        return sum(1 for c in self.citations if c.supported) / len(self.citations)
