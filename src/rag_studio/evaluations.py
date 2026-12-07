"""Evaluation laboratory runner.

Measured metrics (retrieval Recall/Precision/MRR/nDCG, token-F1, citation
support) are computed directly with the grounded metrics module. LLM-judged
metrics are optional, labelled ``llm_judged`` in results, and never mixed
into measured aggregates. The frozen SciFact baseline is imported read-only
from ``benchmarks/results/scifact-results.json``.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from sqlalchemy.orm import Session

from grounded.metrics import (
    bootstrap_ci,
    mean,
    mrr_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    token_f1,
)
from rag_studio.models import EvaluationCase, EvaluationExperiment, EvaluationResult
from rag_studio.retrieval import _chat, config_from_pipeline, run_rag
from rag_studio.serializers import experiment_out

REPO_ROOT = Path(__file__).resolve().parents[2]
SCIFACT_RESULTS = REPO_ROOT / "benchmarks" / "results" / "scifact-results.json"


def _judge(db, settings, *, workspace_id, experiment_config, question, answer, hits_text):
    model_id = experiment_config.get("judge_model_id")
    if not model_id:
        return None
    try:
        result, _model, _provider, _lat = _chat(
            db,
            settings,
            workspace_id=workspace_id,
            model_id=model_id,
            messages=[
                {
                    "role": "system",
                    "content": 'You are an evaluation judge. Score faithfulness (supported by passages) and answer relevancy from 0..1. Return ONLY JSON {"faithfulness": x, "answer_relevancy": y}.',
                },
                {
                    "role": "user",
                    "content": f"Question: {question}\n\nPassages:\n{hits_text[:4000]}\n\nAnswer: {answer}",
                },
            ],
            temperature=0.0,
            max_tokens=128,
        )
        parsed = json.loads(result.text[result.text.find("{") : result.text.rfind("}") + 1])
        return {
            "faithfulness_llm_judged": float(parsed.get("faithfulness", 0.0)),
            "answer_relevancy_llm_judged": float(parsed.get("answer_relevancy", 0.0)),
            "metric_type": "llm_judged (judge model output, not a direct measurement)",
        }
    except Exception as exc:
        return {"judge_error": str(exc)[:300], "metric_type": "llm_judged (failed)"}


def run_experiment_once(db: Session, settings, job) -> dict:
    experiment = db.get(EvaluationExperiment, job.stats.get("experiment_id") or "")
    if experiment is None:
        # Job correlation: evaluations jobs carry the experiment id in stats at creation.
        experiment = (
            db.query(EvaluationExperiment).filter(EvaluationExperiment.id == job.id).one_or_none()
        )
    if experiment is None:
        raise RuntimeError("evaluation experiment not found for job")
    workflow_config = dict(experiment.config or {})
    kb_id = experiment.kb_id or workflow_config.get("kb_id")
    if not kb_id:
        raise RuntimeError("experiment has no knowledge base")
    cases = (
        db.query(EvaluationCase)
        .filter(EvaluationCase.dataset_id == experiment.dataset_id)
        .order_by(EvaluationCase.created_at.asc())
        .all()
    )
    experiment.status = "running"
    db.flush()
    rag_cfg = config_from_pipeline(workflow_config.get("pipeline_config") or {})
    if workflow_config.get("top_k"):
        rag_cfg["top_k"] = int(workflow_config["top_k"])
    per_case: dict[str, list[float]] = {}
    results: list[EvaluationResult] = []
    total_tokens = 0
    total_cost = 0.0
    for case in cases:
        started = time.perf_counter()
        outcome = run_rag(
            db,
            settings,
            workspace_id=experiment.workspace_id,
            kb_ids=[kb_id],
            query=case.question,
            config=rag_cfg,
            model_id=workflow_config.get("model_id"),
            kind="evaluation",
        )
        latency_ms = (time.perf_counter() - started) * 1000.0
        total_tokens += outcome.prompt_tokens + outcome.completion_tokens
        total_cost += outcome.estimated_cost_usd
        ranked_chunks = [h.row.chunk_id for h in outcome.hits]
        ranked_docs = [h.row.document_id for h in outcome.hits]
        metrics: dict[str, float | str] = {}
        if case.relevant_chunk_ids:
            relevance = {cid: 1.0 for cid in case.relevant_chunk_ids}
            metrics["recall@5_chunks"] = recall_at_k(ranked_chunks, case.relevant_chunk_ids, 5)
            metrics["precision@5_chunks"] = precision_at_k(
                ranked_chunks, case.relevant_chunk_ids, 5
            )
            metrics["mrr@5_chunks"] = mrr_at_k(ranked_chunks, case.relevant_chunk_ids, 5)
            metrics["ndcg@5_chunks"] = ndcg_at_k(ranked_chunks, relevance, 5)
        if case.relevant_doc_ids:
            relevance_doc = {did: 1.0 for did in case.relevant_doc_ids}
            metrics["recall@5_docs"] = recall_at_k(ranked_docs, case.relevant_doc_ids, 5)
            metrics["ndcg@5_docs"] = ndcg_at_k(ranked_docs, relevance_doc, 5)
        if case.reference_answer:
            metrics["token_f1"] = token_f1(outcome.answer, case.reference_answer)
        if outcome.citations:
            metrics["citation_support_rate"] = sum(
                1 for c in outcome.citations if c.get("supported")
            ) / len(outcome.citations)
        metrics["latency_ms"] = latency_ms
        metrics["metric_type"] = "measured"
        if workflow_config.get("judge_model_id"):
            judged = _judge(
                db,
                settings,
                workspace_id=experiment.workspace_id,
                experiment_config=workflow_config,
                question=case.question,
                answer=outcome.answer,
                hits_text="\n".join(h.row.text for h in outcome.hits),
            )
            if judged:
                metrics.update({k: v for k, v in judged.items() if k != "metric_type"})
                metrics["judge_metric_type"] = judged.get("metric_type", "")
        for key, value in metrics.items():
            if isinstance(value, (int, float)):
                per_case.setdefault(key, []).append(float(value))
        results.append(
            EvaluationResult(
                experiment_id=experiment.id,
                case_id=case.id,
                metrics=metrics,
                retrieved=[
                    {
                        "chunk_id": h.row.chunk_id,
                        "document_id": h.row.document_id,
                        "score": round(h.score, 6),
                        "rank": h.rank,
                    }
                    for h in outcome.hits
                ],
                answer=outcome.answer,
                latency_ms=latency_ms,
            )
        )
    aggregate: dict[str, float] = {}
    for key, values in per_case.items():
        aggregate[key] = mean(values)
    ci_source = per_case.get("recall@5_chunks") or per_case.get("recall@5_docs") or []
    aggregate["cases"] = float(len(cases))
    aggregate["total_tokens"] = float(total_tokens)
    aggregate["total_estimated_cost_usd"] = float(total_cost)
    if ci_source:
        low, high = bootstrap_ci(ci_source)
        aggregate["primary_recall@5_ci95_low"] = low
        aggregate["primary_recall@5_ci95_high"] = high
    aggregate["metric_note"] = (
        "retrieval/generation metrics above are directly measured; any *_llm_judged keys are judge-model outputs"
    )
    db.add_all(results)
    experiment.metrics = aggregate
    experiment.status = "completed"
    experiment.error = None
    db.flush()
    return {"experiment_id": experiment.id, "cases": len(cases), "metrics": aggregate}


def import_scifact_baseline(db: Session, settings, *, workspace_id: str, user_id: str) -> dict:
    if not SCIFACT_RESULTS.exists():
        raise RuntimeError(
            "frozen SciFact results file not found (benchmarks/results/scifact-results.json)"
        )
    data = json.loads(SCIFACT_RESULTS.read_text(encoding="utf-8"))
    methods = data.get("methods") or {}
    metrics: dict = {
        "source_file": "benchmarks/results/scifact-results.json",
        "dataset": data.get("dataset") or {},
        "config": data.get("config") or {},
    }
    for name, values in methods.items():
        for key, value in values.items():
            if isinstance(value, (int, float)):
                metrics[f"{name}_{key}"] = float(value)
    experiment = EvaluationExperiment(
        workspace_id=workspace_id,
        created_by=user_id,
        name="Frozen baseline — BEIR SciFact (imported, read-only)",
        config={**metrics, "imported_from": "benchmarks/results/scifact-results.json"},
        status="completed",
        source="frozen_benchmark",
        metrics=metrics,
    )
    db.add(experiment)
    db.flush()
    return experiment_out(experiment)
