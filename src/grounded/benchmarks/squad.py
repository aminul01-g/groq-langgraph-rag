"""SQuAD v2 grounded-QA benchmark.

A fixed-seed sample (100 answerable + 100 unanswerable dev questions) measures
the whole pipeline end to end: retrieval of the gold passage, answer
containment of the gold span, gold citation accuracy, and abstention
behaviour. Definitions are fixed in ``docs/benchmark-protocol.md`` before any
numbers are quoted.

Answer correctness is scored by *containment* (the normalised gold span occurs
in the citation-stripped prediction) because grounded answers are sentences,
not spans; token F1 and exact match are reported alongside for comparability.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import statistics
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from grounded.chunking import chunk_document
from grounded.datasets import sha256_file
from grounded.embeddings import Embedder
from grounded.generation import Generator
from grounded.metrics import bootstrap_ci, exact_match, token_f1
from grounded.pipeline import GroundedPipeline, build_searcher
from grounded.types import Chunk

SQUAD_DEV_URL = "https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v2.0.json"
_CITATION_RE = re.compile(r"\[[0-9a-f]{8,32}\]")


@dataclass(frozen=True, slots=True)
class SquadQuestion:
    qid: str
    question: str
    context: str
    title: str
    gold_answer: str | None  # None = unanswerable in SQuAD v2.0


def download_squad_dev(destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / "dev-v2.0.json"
    if not target.exists():
        urllib.request.urlretrieve(SQUAD_DEV_URL, target)
    return target


def load_squad_dev(path: Path) -> list[SquadQuestion]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    questions: list[SquadQuestion] = []
    for article in payload["data"]:
        title = str(article.get("title", ""))
        for paragraph in article["paragraphs"]:
            context = str(paragraph["context"])
            for qa in paragraph["qas"]:
                impossible = bool(qa.get("is_impossible", False))
                answers = qa.get("answers") or []
                gold = None if impossible or not answers else str(answers[0]["text"])
                questions.append(
                    SquadQuestion(
                        qid=str(qa["id"]),
                        question=str(qa["question"]),
                        context=context,
                        title=title,
                        gold_answer=gold,
                    )
                )
    return questions


def sample_questions(
    questions: list[SquadQuestion], *, n_each: int = 100, seed: int = 7
) -> list[SquadQuestion]:
    """Deterministic balanced sample: ``n_each`` answerable + ``n_each`` not."""

    answerable = sorted((q for q in questions if q.gold_answer is not None), key=lambda q: q.qid)
    unanswerable = sorted((q for q in questions if q.gold_answer is None), key=lambda q: q.qid)
    rng = random.Random(seed)
    picked = rng.sample(answerable, min(n_each, len(answerable))) + rng.sample(
        unanswerable, min(n_each, len(unanswerable))
    )
    return sorted(picked, key=lambda q: q.qid)


def corpus_from_questions(questions: list[SquadQuestion]) -> tuple[list[Chunk], dict[str, str]]:
    """Chunk the unique sampled contexts; map context text -> doc id."""

    digests = sorted({hashlib.sha256(q.context.encode()).hexdigest()[:12] for q in questions})
    doc_id_by_digest = {digest: f"ctx-{index}" for index, digest in enumerate(digests)}
    chunks: list[Chunk] = []
    seen: set[str] = set()
    digest_by_context = {
        q.context: hashlib.sha256(q.context.encode()).hexdigest()[:12] for q in questions
    }
    title_by_context = {q.context: q.title for q in questions}
    for context in sorted(digest_by_context, key=lambda c: digest_by_context[c]):
        digest = digest_by_context[context]
        if digest in seen:
            continue
        seen.add(digest)
        doc_id = doc_id_by_digest[digest]
        chunks.extend(chunk_document(doc_id, context, title=title_by_context[context]))
    return chunks, doc_id_by_digest


def strip_citations(text: str) -> str:
    return _CITATION_RE.sub("", text).strip()


def answer_contained(prediction: str, gold: str) -> float:
    def norm(value: str) -> str:
        return " ".join(value.lower().split())

    return 1.0 if norm(gold) and norm(gold) in norm(prediction) else 0.0


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(pct * len(ordered)))]


def run_squad(
    *,
    data_dir: Path,
    out_dir: Path,
    embedder: Embedder,
    generator: Generator,
    n_each: int = 100,
    seed: int = 7,
    label: str = "template",
    max_questions: int | None = None,
) -> dict[str, Any]:
    dataset_path = download_squad_dev(data_dir)
    all_questions = load_squad_dev(dataset_path)
    sampled = sample_questions(all_questions, n_each=n_each, seed=seed)
    if max_questions is not None:
        sampled = sampled[:max_questions]

    chunks, doc_id_by_digest = corpus_from_questions(sampled)
    chunks_by_doc: dict[str, list[str]] = {}
    for chunk in chunks:
        chunks_by_doc.setdefault(chunk.doc_id, []).append(chunk.chunk_id)

    def gold_chunk_ids(question: SquadQuestion) -> set[str]:
        digest = hashlib.sha256(question.context.encode()).hexdigest()[:12]
        doc_id = doc_id_by_digest[digest]
        return set(chunks_by_doc.get(doc_id, []))

    pipeline = GroundedPipeline(build_searcher(chunks, embedder), generator)

    rows: list[dict[str, Any]] = []
    latencies: list[float] = []
    for question in sampled:
        gold_ids = gold_chunk_ids(question)
        trace = pipeline.ask(question.question)
        total_ms = sum(trace.timings_ms.values())
        latencies.append(total_ms)
        answer = trace.answer
        abstained = answer is None or answer.abstained
        hit_ids = [hit.chunk.chunk_id for hit in trace.hits]
        retrieval_hit = float(any(cid in gold_ids for cid in hit_ids[:5])) if gold_ids else 0.0

        row: dict[str, Any] = {
            "qid": question.qid,
            "question": question.question,
            "answerable": question.gold_answer is not None,
            "gold_answer": question.gold_answer,
            "abstained": abstained,
            "retrieval_recall@5": retrieval_hit,
            "latency_ms": round(total_ms, 2),
            "route": trace.route,
        }
        if not abstained and answer is not None:
            prediction = strip_citations(answer.text)
            row["prediction"] = prediction[:400]
            supported = [c for c in answer.citations if c.supported]
            row["citations_total"] = len(answer.citations)
            row["citations_supported"] = len(supported)
            if question.gold_answer is not None:
                row["containment"] = answer_contained(prediction, question.gold_answer)
                row["token_f1"] = round(token_f1(prediction, question.gold_answer), 4)
                row["exact_match"] = exact_match(prediction, question.gold_answer)
                row["citations_gold_correct"] = sum(1 for c in supported if c.chunk_id in gold_ids)
            row["prompt_tokens"] = answer.prompt_tokens
            row["completion_tokens"] = answer.completion_tokens
            row["cost_usd"] = answer.cost_usd
        rows.append(row)

    answerable_rows = [r for r in rows if r["answerable"]]
    unanswerable_rows = [r for r in rows if not r["answerable"]]
    answered_answerable = [r for r in answerable_rows if not r["abstained"]]

    def mean_of(key: str, subset: list[dict[str, Any]]) -> float:
        values = [float(r[key]) for r in subset if key in r]
        return round(statistics.fmean(values), 4) if values else 0.0

    def ci_of(key: str, subset: list[dict[str, Any]]) -> list[float]:
        values = [float(r[key]) for r in subset if key in r]
        low, high = bootstrap_ci(values)
        return [round(low, 4), round(high, 4)]

    total_citations = sum(int(r.get("citations_supported", 0)) for r in answered_answerable)
    gold_correct = sum(int(r.get("citations_gold_correct", 0)) for r in answered_answerable)

    results: dict[str, Any] = {
        "dataset": {
            "name": "SQuAD v2.0 dev (seeded sample)",
            "file": "dev-v2.0.json",
            "sha256": sha256_file(dataset_path),
            "seed": seed,
            "n_each": n_each,
            "questions": len(sampled),
            "answerable": len(answerable_rows),
            "unanswerable": len(unanswerable_rows),
            "contexts": len({q.context for q in sampled}),
            "chunks": len(chunks),
        },
        "config": {
            "generator": label,
            "model": generator.name,
            "embedder": embedder.name,
            "top_k": 5,
            "containment_threshold": 0.55,
        },
        "metrics": {
            "retrieval_recall@5": mean_of("retrieval_recall@5", rows),
            "answerable_abstain_rate": round(
                sum(1 for r in answerable_rows if r["abstained"]) / max(len(answerable_rows), 1), 4
            ),
            "unanswerable_abstain_rate": round(
                sum(1 for r in unanswerable_rows if r["abstained"])
                / max(len(unanswerable_rows), 1),
                4,
            ),
            "containment": mean_of("containment", answered_answerable),
            "containment_ci95": ci_of("containment", answered_answerable),
            "token_f1": mean_of("token_f1", answered_answerable),
            "exact_match": mean_of("exact_match", answered_answerable),
            "citation_gold_accuracy": round(gold_correct / total_citations, 4)
            if total_citations
            else 0.0,
            "answered_answerable": len(answered_answerable),
            "latency_p50_ms": round(statistics.median(latencies), 2) if latencies else 0.0,
            "latency_p95_ms": round(_percentile(latencies, 0.95), 2),
            "total_prompt_tokens": sum(int(r.get("prompt_tokens", 0)) for r in rows),
            "total_cost_usd": round(sum(float(r.get("cost_usd", 0.0)) for r in rows), 6),
        },
        "rows": rows,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = "" if label == "template" else f"-{label}"
    (out_dir / f"squad-results{suffix}.json").write_text(
        json.dumps(results, indent=2, sort_keys=True), encoding="utf-8"
    )
    (out_dir / f"squad-results{suffix}.md").write_text(
        render_squad_markdown(results), encoding="utf-8"
    )
    return results


def render_squad_markdown(results: dict[str, Any]) -> str:
    dataset: dict[str, Any] = results["dataset"]
    config: dict[str, Any] = results["config"]
    metrics: dict[str, Any] = results["metrics"]
    lines = [
        "# SQuAD v2 grounded-QA evaluation",
        "",
        f"- Sample: {dataset['answerable']} answerable + {dataset['unanswerable']} unanswerable (seed {dataset['seed']})",
        f"- Contexts / chunks: {dataset['contexts']} / {dataset['chunks']}",
        f"- Generator: `{config['model']}` · Embedder: `{config['embedder']}`",
        f"- Dataset SHA-256: `{dataset['sha256']}`",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Retrieval Recall@5 (gold passage) | {metrics['retrieval_recall@5']:.4f} |",
        f"| Answer containment (answered answerable) | {metrics['containment']:.4f} |",
        f"| Token F1 (answered answerable) | {metrics['token_f1']:.4f} |",
        f"| Exact match | {metrics['exact_match']:.4f} |",
        f"| Citation gold accuracy | {metrics['citation_gold_accuracy']:.4f} |",
        f"| Abstention on unanswerable (correct refusal) | {metrics['unanswerable_abstain_rate']:.4f} |",
        f"| Abstention on answerable (over-refusal) | {metrics['answerable_abstain_rate']:.4f} |",
        f"| Latency p50 / p95 (ms) | {metrics['latency_p50_ms']:.1f} / {metrics['latency_p95_ms']:.1f} |",
        "",
        "Definitions are fixed in `docs/benchmark-protocol.md`.",
        "Reproduce: `python -m grounded.cli benchmark squad`",
    ]
    return "\n".join(lines) + "\n"
