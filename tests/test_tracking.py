"""Tests for eval experiment tracking (eval/tracking.py).

Runs the eval harness in mock mode with tracking enabled and asserts a
run was created with the expected parameters, metrics, tag, and artifacts.
Uses a temporary MLflow tracking URI, so no real mlruns/ directory is
touched. Mock mode only: no API keys and no live backend are needed, and
the numbers asserted here describe the mock, not the RAG system.
"""

import json
import os
import sys
from pathlib import Path

import pytest

# MLflow 3.x refuses the filesystem tracking backend unless this opt-in
# is set (see eval/tracking.py). The tests use a temporary file store.
os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")

REPO_ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = REPO_ROOT / "eval"

sys.path.insert(0, str(EVAL_DIR))

import evaluate_rag  # noqa: E402
from tracking import DEFAULT_MODEL, log_eval_run  # noqa: E402

try:
    from mlflow.tracking import MlflowClient
except ImportError:  # pragma: no cover - mlflow is a listed requirement
    MlflowClient = None

pytestmark = pytest.mark.skipif(MlflowClient is None, reason="mlflow is not installed")


def _small_dataset():
    return [
        {
            "question": "How is routing handled?",
            "reference_answer": "The alpha protocol handles routing.",
            "source_section": "Architecture",
            "answerable": True,
        },
        {
            "question": "What protocol handles ingestion?",
            "reference_answer": "The alpha protocol handles ingestion.",
            "source_section": "Architecture",
            "answerable": True,
        },
        {
            "question": "What is the capital of Atlantis?",
            "reference_answer": None,
            "source_section": "Not in corpus (unanswerable)",
            "answerable": False,
        },
    ]


def test_mock_run_logged_with_params_metrics_and_tag(tmp_path):
    tracking_uri = f"file://{tmp_path / 'mlruns'}"
    result = evaluate_rag.self_test(_small_dataset())
    assert result["questions"] == 3
    assert result["answerable"]["n"] == 2
    assert result["unanswerable"]["n"] == 1

    out_path = tmp_path / "eval_results.json"
    out_path.write_text(json.dumps(result, indent=2) + "\n")
    rows_path = tmp_path / "eval_results_rows.jsonl"
    rows_path.write_text("".join(json.dumps(r) + "\n" for r in result["rows"]))

    run_id = log_eval_run(
        result,
        mode="mock",
        dataset_path=EVAL_DIR / "labelled_dataset.jsonl",
        out_path=out_path,
        rows_path=rows_path,
        tracking_uri=tracking_uri,
    )
    assert run_id

    run = MlflowClient(tracking_uri).get_run(run_id)
    # Tag: mock, never real, for a self-test run.
    assert run.data.tags["mode"] == "mock"
    assert run.data.tags["dataset_version"] != "unknown"
    # Parameters: config of the system under evaluation.
    assert run.data.params["model"] == DEFAULT_MODEL
    assert run.data.params["embedding_model"] == "sentence-transformers/all-MiniLM-L6-v2"
    assert run.data.params["pinecone_index"] == "rag-index"
    assert run.data.params["dataset_questions"] == "3"
    assert run.data.params["dataset_answerable"] == "2"
    assert run.data.params["dataset_unanswerable"] == "1"
    assert run.data.params["git_commit"] != "unknown"
    # Metrics: exactly the harness metrics, no invented ones.
    assert run.data.metrics["token_f1_mean"] == pytest.approx(result["token_f1_mean"])
    assert run.data.metrics["context_overlap_mean"] == pytest.approx(result["context_overlap_mean"])
    assert run.data.metrics["route_rag_lookup"] == 3.0
    assert run.data.metrics["latency_p50_s"] == pytest.approx(result["latency_p50_s"])
    # Artifacts: full results JSON and per-question rows.
    artifacts = {a.path for a in MlflowClient(tracking_uri).list_artifacts(run_id)}
    assert "eval_results.json" in artifacts
    assert "eval_results_rows.jsonl" in artifacts


def test_invalid_mode_rejected(tmp_path):
    result = evaluate_rag.self_test(_small_dataset())
    with pytest.raises(ValueError, match="mode must be 'mock' or 'real'"):
        log_eval_run(result, mode="self_test", tracking_uri=f"file://{tmp_path / 'mlruns'}")
