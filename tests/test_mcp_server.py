"""Tests for the MCP server tools (offline: hashing embedder + template generator)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

CORPUS_TEXT = (
    "# Architecture\n\nThe API gateway serves traffic on port 8000 with a rate limit. "
    "The web dashboard is a static site deployed to the edge.\n\n"
    "The worker consumes jobs from the queue and writes results to object storage. "
    "The gateway enforces per-client rate limits."
)


@pytest.fixture()
def server_env(tmp_path, monkeypatch) -> Path:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "architecture.md").write_text(CORPUS_TEXT, encoding="utf-8")
    dataset = tmp_path / "dataset.jsonl"
    dataset.write_text(
        '{"question": "Which port does the gateway use?", '
        '"reference_answer": "The API gateway serves traffic on port 8000.", '
        '"answerable": true, "source_section": "Architecture"}\n'
        '{"question": "What is the colour of the sky on Mars?", '
        '"reference_answer": null, '
        '"answerable": false, "source_section": "Not in corpus"}\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("GROUNDED_CORPUS", str(corpus))
    monkeypatch.setenv("GROUNDED_DATASET", str(dataset))
    monkeypatch.setenv("GROUNDED_EMBEDDER", "hashing")
    monkeypatch.setenv("GROUNDED_GENERATOR", "template")
    monkeypatch.setenv("GROUNDED_TRACE_DIR", str(tmp_path / "traces"))

    import grounded.mcp_server as mcp_server

    mcp_server._reset_state()
    yield mcp_server
    mcp_server._reset_state()


def test_tools_registered(server_env) -> None:
    import asyncio

    tools = asyncio.run(server_env.mcp.list_tools())
    names = {t.name for t in tools}
    assert {"search_documents", "answer_question", "evaluate_grounding"} <= names
    assert all(t.description for t in tools)


def test_search_documents_returns_hits(server_env) -> None:
    result = server_env.search_documents("port and rate limit", k=3)
    assert result["k"] == 3
    assert result["hits"]
    assert {"chunk_id", "doc_id", "score", "rank", "preview"} <= set(result["hits"][0])


def test_answer_question_is_grounded_and_traced(server_env) -> None:
    result = server_env.answer_question("Which port does the gateway serve traffic on?", k=3)
    assert result["question"].startswith("Which port")
    assert result["trace_id"]
    assert result["route"] in {"retrieve", "abstain"}
    if not result["abstained"]:
        assert "8000" in result["answer"]
        assert result["citations"]
        assert all(c["supported"] for c in result["citations"])
    # the span landed in the trace dir
    spans = server_env.JsonlTracer(os.environ["GROUNDED_TRACE_DIR"], service="grounded-mcp").spans()
    assert spans and spans[-1]["operation"] == "ask"


def test_answer_question_off_corpus_is_the_documented_weakness(server_env) -> None:
    """The extractive template quotes a supported-but-irrelevant sentence
    instead of abstaining — the paper's reported "extractive abstention = 0.00".
    This test pins that known limitation so a fix (e.g. relevance gating)
    shows up as a deliberate change, not a silent one."""
    result = server_env.answer_question("Who won the 1998 World Cup?", k=3)
    if result["abstained"]:
        pytest.skip("relevance gating added — update the paper's abstention finding")
    assert result["route"] == "retrieve"
    assert "World Cup" not in result["answer"]  # it quotes, it does not hallucinate


def test_evaluate_grounding_metrics(server_env) -> None:
    result = server_env.evaluate_grounding(limit=10)
    assert result["n"] == 2
    assert result["answerable"] == 1
    assert result["unanswerable"] == 1
    assert "answered_rate_answerable" in result
    assert "abstention_rate_unanswerable" in result
    assert "citation_support_rate" in result
    assert "worst_cases" in result
    assert 0.0 <= result["mean_token_f1"] <= 1.0


def test_evaluate_grounding_missing_dataset(server_env, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GROUNDED_DATASET", str(tmp_path / "nope.jsonl"))
    with pytest.raises(ValueError):
        server_env.evaluate_grounding()
