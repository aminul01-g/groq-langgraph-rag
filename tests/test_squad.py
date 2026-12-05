"""Tests for the SQuAD sampler, scoring helpers, and benchmark smoke run."""

from __future__ import annotations

import json

from grounded.benchmarks.squad import (
    SquadQuestion,
    answer_contained,
    run_squad,
    sample_questions,
    strip_citations,
)
from grounded.embeddings import HashingEmbedder
from grounded.generation import TemplateGenerator


def _q(qid: str, answerable: bool) -> SquadQuestion:
    return SquadQuestion(
        qid=qid,
        question=f"Question {qid}?",
        context=f"Context for {qid}. It contains facts.",
        title="T",
        gold_answer=f"answer {qid}" if answerable else None,
    )


def test_sampler_is_deterministic_and_balanced():
    questions = [_q(f"a{i}", True) for i in range(50)] + [_q(f"u{i}", False) for i in range(50)]
    first = sample_questions(questions, n_each=10, seed=7)
    second = sample_questions(questions, n_each=10, seed=7)
    assert [q.qid for q in first] == [q.qid for q in second]
    assert sum(1 for q in first if q.gold_answer) == 10
    assert sum(1 for q in first if q.gold_answer is None) == 10


def test_strip_citations_and_containment():
    assert strip_citations("Port 8000 [abcd1234abcd1234].") == "Port 8000 ."
    assert answer_contained("The backend runs on port 8000.", "8000") == 1.0
    assert answer_contained("The backend runs on port 8501.", "8000") == 0.0


def _write_fixture(path):
    payload = {
        "data": [
            {
                "title": "Animals",
                "paragraphs": [
                    {
                        "context": (
                            "The octopus has three hearts and blue blood. "
                            "Its blood uses copper-based hemocyanin."
                        ),
                        "qas": [
                            {
                                "id": "q1",
                                "question": "How many hearts does an octopus have?",
                                "answers": [{"text": "three"}],
                                "is_impossible": False,
                            },
                            {
                                "id": "q2",
                                "question": "What is the capital of France?",
                                "answers": [],
                                "is_impossible": True,
                            },
                        ],
                    },
                    {
                        "context": (
                            "Photosynthesis converts sunlight into chemical energy. "
                            "Chlorophyll absorbs light in plant leaves."
                        ),
                        "qas": [
                            {
                                "id": "q3",
                                "question": "What does photosynthesis convert?",
                                "answers": [{"text": "sunlight"}],
                                "is_impossible": False,
                            }
                        ],
                    },
                ],
            }
        ]
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_squad_benchmark_smoke(tmp_path):
    data_dir = tmp_path / "data"
    _write_fixture(data_dir / "dev-v2.0.json")

    results = run_squad(
        data_dir=data_dir,
        out_dir=tmp_path / "out",
        embedder=HashingEmbedder(dim=256),
        generator=TemplateGenerator(),
        n_each=10,
        seed=7,
    )

    assert results["dataset"]["questions"] == 3
    assert results["dataset"]["answerable"] == 2
    assert results["dataset"]["unanswerable"] == 1
    metrics = results["metrics"]
    assert 0.0 <= metrics["retrieval_recall@5"] <= 1.0
    assert 0.0 <= metrics["containment"] <= 1.0
    assert (tmp_path / "out" / "squad-results.json").exists()
    assert (tmp_path / "out" / "squad-results.md").exists()
