"""Log an evaluation run to local MLflow (file store).

One MLflow run per evaluation, so metric history survives beyond the single
committed results JSON. Tracking is local only: the default tracking URI is
``<repo root>/mlruns`` (gitignored) and no hosted server or cloud account
is involved.

Every run is tagged ``mock`` or ``real`` explicitly. Only runs tagged
``real`` count as system measurements — a mock self-test run describes the
harness, not the RAG system, and must never be quoted as performance.

This module is deliberately small and independent of the backend: it only
needs ``mlflow`` plus the standard library, so the eval harness keeps
working (with tracking skipped and a warning) on a machine where mlflow
is not installed.

Model / index / embedding defaults mirror ``backend/config.py`` and
``backend/agent.py``. If those change, update the defaults here too.
"""
import hashlib
import os
import subprocess
from datetime import date
from pathlib import Path

EXPERIMENT_NAME = "rag-evaluation"

# Defaults mirror the backend configuration (backend/config.py,
# backend/agent.py). Kept as constants here so the harness stays
# importable without the backend's API-key-dependent modules.
DEFAULT_MODEL = "openai/gpt-oss-120b"
DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_PINECONE_INDEX = "rag-index"
DEFAULT_PINECONE_REGION = "us-east-1"
DEFAULT_RETRIEVAL_K = 3


def repo_root():
    return Path(__file__).resolve().parent.parent


def dataset_version(dataset_path):
    """Short content hash of the dataset file: the dataset version.

    Returns "unknown" when the file cannot be read, so a missing dataset
    never breaks logging.
    """
    try:
        digest = hashlib.sha256(Path(dataset_path).read_bytes()).hexdigest()
        return digest[:8]
    except OSError:
        return "unknown"


def git_commit():
    """Current HEAD commit, or "unknown" outside a git checkout."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo_root(),
            capture_output=True, text=True, timeout=10, check=True)
        return out.stdout.strip()
    except Exception:
        return "unknown"


def _metrics_from_result(result):
    """Flatten the harness result dict into loggable (name, value) pairs.

    ``None`` values are skipped: MLflow cannot log them, and a missing
    metric (e.g. no judge verdicts on a run) should be absent, not zero.
    """
    metrics = {}
    for key in ("token_f1_mean", "context_overlap_mean",
                "latency_p50_s", "latency_p95_s"):
        if result.get(key) is not None:
            metrics[key] = float(result[key])
    answerable = result.get("answerable") or {}
    if answerable.get("judge_sufficient_rate") is not None:
        metrics["judge_sufficient_rate"] = float(answerable["judge_sufficient_rate"])
    unanswerable = result.get("unanswerable") or {}
    if unanswerable.get("abstention_marker_rate") is not None:
        metrics["abstention_marker_rate"] = float(unanswerable["abstention_marker_rate"])
    for route, count in (result.get("routes") or {}).items():
        metrics[f"route_{route}"] = float(count)
    if result.get("errors") is not None:
        metrics["errors"] = float(result["errors"])
    return metrics


def log_eval_run(result, *, mode, dataset_path=None, out_path=None,
                 rows_path=None, tracking_uri=None, run_name=None):
    """Log one evaluation result to MLflow. Returns the run ID, or None
    when mlflow is not installed (tracking is skipped, never fatal).

    ``mode`` must be "mock" (harness self-test) or "real" (live backend).
    ``result`` is the dict returned by ``evaluate()`` / ``self_test()``.
    ``out_path`` is the results JSON file and ``rows_path`` the per-question
    JSONL file; both are logged as artifacts when they exist.
    """
    if mode not in ("mock", "real"):
        raise ValueError(f"mode must be 'mock' or 'real', got {mode!r}")
    try:
        import mlflow
    except ImportError:
        print("WARNING: mlflow is not installed; skipping experiment tracking "
              "(pip install -r requirements.txt to enable it).")
        return None

    questions = result.get("questions", 0)
    answerable_n = (result.get("answerable") or {}).get("n", 0)
    unanswerable_n = (result.get("unanswerable") or {}).get("n", 0)
    version = dataset_version(dataset_path) if dataset_path else "unknown"
    if tracking_uri is None:
        tracking_uri = f"file://{repo_root() / 'mlruns'}"
    if tracking_uri.startswith("file://"):
        # MLflow 3.x keeps the filesystem tracking backend in maintenance
        # mode and refuses it unless this opt-in is set. The file store
        # is the intended backend here (local, no server), so opt in
        # explicitly rather than silently switching to a database backend.
        os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(EXPERIMENT_NAME)
    if run_name is None:
        run_name = f"{date.today().isoformat()}-{mode}-{questions}q"

    with mlflow.start_run(run_name=run_name) as run:
        mlflow.set_tag("mode", mode)
        mlflow.set_tag("dataset_version", version)
        mlflow.log_params({
            "model": DEFAULT_MODEL,
            "embedding_model": DEFAULT_EMBEDDING_MODEL,
            "pinecone_index": DEFAULT_PINECONE_INDEX,
            "pinecone_region": DEFAULT_PINECONE_REGION,
            "retrieval_k": str(DEFAULT_RETRIEVAL_K),
            "dataset_questions": str(questions),
            "dataset_answerable": str(answerable_n),
            "dataset_unanswerable": str(unanswerable_n),
            "dataset_version": version,
            "git_commit": git_commit(),
        })
        for name, value in _metrics_from_result(result).items():
            mlflow.log_metric(name, value)
        for artifact in (out_path, rows_path):
            if artifact and Path(artifact).exists():
                mlflow.log_artifact(str(artifact))
        print(f"Logged MLflow run {run.info.run_id} "
              f"(mode={mode}, dataset_version={version}) "
              f"to {tracking_uri}")
        return run.info.run_id
