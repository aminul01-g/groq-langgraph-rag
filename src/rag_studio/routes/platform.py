"""Evaluation laboratory, agents, knowledge graph, API keys, webhooks,
usage, audit logs, and workspace export."""

from __future__ import annotations

import csv
import io
import json
from datetime import timedelta

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from rag_studio.agents import run_agent
from rag_studio.db import utcnow
from rag_studio.deps import (
    Principal,
    audit,
    get_db,
    get_principal,
    require_scope,
    require_workspace,
)
from rag_studio.evaluations import import_scifact_baseline
from rag_studio.ingestion import create_ingestion_job, run_job_by_id
from rag_studio.insights import (
    contradiction_scan,
    discover_topics,
    knowledge_gaps,
    research_brief,
    temporal_coverage,
)
from rag_studio.models import (
    ApiKey,
    AuditLog,
    Document,
    DocumentChunk,
    Entity,
    EvaluationCase,
    EvaluationDataset,
    EvaluationExperiment,
    EvaluationResult,
    KnowledgeBase,
    Provider,
    Relationship,
    UsageRecord,
    Webhook,
    WebhookDelivery,
    Workspace,
)
from rag_studio.providers import ProviderError
from rag_studio.schemas import (
    AgentRunRequest,
    ApiKeyCreate,
    CaseCreate,
    CasesBulkImport,
    DatasetCreate,
    ExperimentCreate,
    GraphExtractRequest,
    ResearchBriefRequest,
    WebhookCreate,
)
from rag_studio.security import encrypt_secret, generate_api_key
from rag_studio.serializers import (
    api_key_out,
    audit_out,
    case_out,
    dataset_out,
    delivery_out,
    experiment_out,
    result_out,
    usage_out,
    webhook_out,
)

router = APIRouter(tags=["platform"])


def _dataset(db, workspace_id, dataset_id):
    row = db.get(EvaluationDataset, dataset_id)
    if row is None or row.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "dataset not found")
    return row


def _experiment(db, workspace_id, experiment_id):
    row = db.get(EvaluationExperiment, experiment_id)
    if row is None or row.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "experiment not found")
    return row


def _schedule(background: BackgroundTasks, request: Request, job_id: str) -> None:
    background.add_task(
        run_job_by_id, request.app.state.session_factory, request.app.state.settings, job_id
    )


# ---------------------------------------------------------------- evaluations


@router.get("/workspaces/{workspace_id}/evaluation-datasets")
def list_datasets(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "viewer")
    rows = (
        db.query(EvaluationDataset)
        .filter(EvaluationDataset.workspace_id == workspace_id)
        .order_by(EvaluationDataset.created_at.desc())
        .all()
    )
    return [dataset_out(d) for d in rows]


@router.post("/workspaces/{workspace_id}/evaluation-datasets", status_code=status.HTTP_201_CREATED)
def create_dataset(
    workspace_id: str,
    payload: DatasetCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    row = EvaluationDataset(
        workspace_id=workspace_id,
        created_by=principal.user_id,
        name=payload.name.strip(),
        description=payload.description,
        version=payload.version,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return dataset_out(row)


@router.get("/workspaces/{workspace_id}/evaluation-datasets/{dataset_id}")
def get_dataset(
    workspace_id: str,
    dataset_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    row = _dataset(db, workspace_id, dataset_id)
    out = dataset_out(row)
    cases = (
        db.query(EvaluationCase)
        .filter(EvaluationCase.dataset_id == row.id)
        .order_by(EvaluationCase.created_at.asc())
        .all()
    )
    out["cases"] = [case_out(c) for c in cases]
    out["case_count"] = len(cases)
    return out


@router.delete("/workspaces/{workspace_id}/evaluation-datasets/{dataset_id}")
def delete_dataset(
    workspace_id: str,
    dataset_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    db.delete(_dataset(db, workspace_id, dataset_id))
    db.commit()
    return {"detail": "dataset deleted"}


@router.post(
    "/workspaces/{workspace_id}/evaluation-datasets/{dataset_id}/cases",
    status_code=status.HTTP_201_CREATED,
)
def add_case(
    workspace_id: str,
    dataset_id: str,
    payload: CaseCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    _dataset(db, workspace_id, dataset_id)
    row = EvaluationCase(
        dataset_id=dataset_id,
        question=payload.question,
        reference_answer=payload.reference_answer,
        relevant_chunk_ids=payload.relevant_chunk_ids,
        relevant_doc_ids=payload.relevant_doc_ids,
        case_metadata=payload.case_metadata,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return case_out(row)


@router.post(
    "/workspaces/{workspace_id}/evaluation-datasets/{dataset_id}/cases/bulk",
    status_code=status.HTTP_201_CREATED,
)
def bulk_cases(
    workspace_id: str,
    dataset_id: str,
    payload: CasesBulkImport,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    _dataset(db, workspace_id, dataset_id)
    rows = []
    for item in payload.cases:
        row = EvaluationCase(
            dataset_id=dataset_id,
            question=item.question,
            reference_answer=item.reference_answer,
            relevant_chunk_ids=item.relevant_chunk_ids,
            relevant_doc_ids=item.relevant_doc_ids,
            case_metadata=item.case_metadata,
        )
        db.add(row)
        rows.append(row)
    db.commit()
    return [case_out(r) for r in rows]


@router.post(
    "/workspaces/{workspace_id}/evaluation-datasets/{dataset_id}/cases/import-jsonl",
    status_code=status.HTTP_201_CREATED,
)
async def import_cases_jsonl(
    workspace_id: str,
    dataset_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    _dataset(db, workspace_id, dataset_id)
    raw = (await file.read()).decode("utf-8", errors="replace")
    rows = []
    errors = []
    for lineno, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            question = obj.get("question") or obj.get("query")
            if not question:
                raise ValueError("missing question")
            rows.append(
                EvaluationCase(
                    dataset_id=dataset_id,
                    question=str(question),
                    reference_answer=str(obj.get("reference_answer") or obj.get("answer") or ""),
                    relevant_chunk_ids=list(obj.get("relevant_chunk_ids") or []),
                    relevant_doc_ids=list(obj.get("relevant_doc_ids") or []),
                    case_metadata=dict(obj.get("metadata") or {}),
                )
            )
        except Exception as exc:
            errors.append({"line": lineno, "error": str(exc)})
    db.add_all(rows)
    db.commit()
    return {"imported": len(rows), "errors": errors}


@router.get("/workspaces/{workspace_id}/evaluation-experiments")
def list_experiments(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "viewer")
    rows = (
        db.query(EvaluationExperiment)
        .filter(EvaluationExperiment.workspace_id == workspace_id)
        .order_by(EvaluationExperiment.created_at.desc())
        .all()
    )
    return [experiment_out(e) for e in rows]


@router.post(
    "/workspaces/{workspace_id}/evaluation-experiments", status_code=status.HTTP_202_ACCEPTED
)
def create_experiment(
    workspace_id: str,
    payload: ExperimentCreate,
    background: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    dataset_id = (payload.config or {}).get("dataset_id")
    if not dataset_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "config.dataset_id is required")
    _dataset(db, workspace_id, dataset_id)
    experiment = EvaluationExperiment(
        workspace_id=workspace_id,
        dataset_id=dataset_id,
        created_by=principal.user_id,
        name=payload.name or "Evaluation experiment",
        kb_id=payload.kb_id,
        pipeline_id=payload.pipeline_id,
        config=payload.config or {},
        status="queued",
    )
    db.add(experiment)
    db.flush()
    job = create_ingestion_job(
        db,
        workspace_id=workspace_id,
        kb_id=payload.kb_id,
        document_id=None,
        user_id=principal.user_id,
        job_type="evaluation",
        idempotency_key=f"evaluation:{experiment.id}",
    )
    job.stats = {"experiment_id": experiment.id}
    audit(
        db,
        action="evaluation.experiment.created",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="evaluation_experiment",
        resource_id=experiment.id,
    )
    db.commit()
    _schedule(background, request, job.id)
    db.refresh(experiment)
    return experiment_out(experiment)


@router.get("/workspaces/{workspace_id}/evaluation-experiments/{experiment_id}")
def get_experiment(
    workspace_id: str,
    experiment_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    experiment = _experiment(db, workspace_id, experiment_id)
    out = experiment_out(experiment)
    results = (
        db.query(EvaluationResult).filter(EvaluationResult.experiment_id == experiment.id).all()
    )
    out["results"] = [result_out(r) for r in results]
    return out


@router.post(
    "/workspaces/{workspace_id}/evaluation-experiments/baseline/scifact/import",
    status_code=status.HTTP_201_CREATED,
)
def import_baseline(
    workspace_id: str,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    try:
        out = import_scifact_baseline(
            db, settings, workspace_id=workspace_id, user_id=principal.user_id
        )
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    db.commit()
    return out


@router.get("/workspaces/{workspace_id}/evaluation-experiments/compare")
def compare_experiments(
    workspace_id: str,
    ids: str = "",
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    if not ids:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "ids query parameter (comma-separated) is required"
        )
    wanted = [part.strip() for part in ids.split(",") if part.strip()]
    experiments = [_experiment(db, workspace_id, exp_id) for exp_id in wanted]
    keys: set[str] = set()
    for exp in experiments:
        keys.update(k for k, v in (exp.metrics or {}).items() if isinstance(v, (int, float)))
    comparison = {
        exp.id: {
            "name": exp.name,
            "status": exp.status,
            "source": exp.source,
            "metrics": {k: (exp.metrics or {}).get(k) for k in sorted(keys)},
            "created_at": exp.created_at.isoformat() if exp.created_at else None,
        }
        for exp in experiments
    }
    return {"experiments": comparison, "metric_keys": sorted(keys)}


@router.get("/workspaces/{workspace_id}/evaluation-experiments/{experiment_id}/export")
def export_experiment(
    workspace_id: str,
    experiment_id: str,
    format: str = "json",
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    experiment = _experiment(db, workspace_id, experiment_id)
    results = (
        db.query(EvaluationResult).filter(EvaluationResult.experiment_id == experiment.id).all()
    )
    if format == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        metric_keys = sorted(
            {
                k
                for r in results
                for k, v in (r.metrics or {}).items()
                if isinstance(v, (int, float))
            }
        )
        writer.writerow(["case_id", "latency_ms", "answer", *metric_keys])
        for row in results:
            writer.writerow(
                [
                    row.case_id,
                    row.latency_ms,
                    row.answer[:500],
                    *[row.metrics.get(k, "") for k in metric_keys],
                ]
            )
        return PlainTextResponse(
            buffer.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{experiment.id}.csv"'},
        )
    return {"experiment": experiment_out(experiment), "results": [result_out(r) for r in results]}


# ---------------------------------------------------------------------- agents


@router.post("/workspaces/{workspace_id}/agents/run")
def run_agent_endpoint(
    workspace_id: str,
    payload: AgentRunRequest,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    try:
        result = run_agent(
            db,
            settings,
            workspace_id=workspace_id,
            kb_ids=payload.kb_ids,
            task_type=payload.task_type,
            prompt=payload.prompt,
            model_id=payload.model_id,
            user_id=principal.user_id,
            max_steps=payload.max_steps,
        )
    except ProviderError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    audit(
        db,
        action="agent.run",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="agent",
        resource_id=result["trace_id"],
        metadata={"task_type": payload.task_type},
    )
    db.commit()
    return result


# ----------------------------------------------------------------------- graph


@router.get("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/graph")
def get_graph(
    workspace_id: str,
    kb_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None or kb.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "knowledge base not found")
    entities = db.query(Entity).filter(Entity.kb_id == kb_id).limit(500).all()
    relationships = db.query(Relationship).filter(Relationship.kb_id == kb_id).limit(1000).all()
    by_id = {e.id: e for e in entities}
    nodes = [{"id": e.id, "name": e.name, "type": e.entity_type} for e in entities]
    edges = [
        {
            "id": r.id,
            "source": r.source_entity_id,
            "target": r.target_entity_id,
            "relation": r.relation,
            "source_name": by_id[r.source_entity_id].name if r.source_entity_id in by_id else None,
            "target_name": by_id[r.target_entity_id].name if r.target_entity_id in by_id else None,
            "document_id": r.document_id,
            "chunk_id": r.chunk_id,
            "evidence": r.evidence,
            "confidence": r.confidence,
        }
        for r in relationships
    ]
    return {"nodes": nodes, "edges": edges}


@router.post(
    "/workspaces/{workspace_id}/knowledge-bases/{kb_id}/graph/extract",
    status_code=status.HTTP_202_ACCEPTED,
)
def extract_graph(
    workspace_id: str,
    kb_id: str,
    payload: GraphExtractRequest,
    background: BackgroundTasks,
    request: Request,
    model_id: str = "",
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None or kb.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "knowledge base not found")
    job = create_ingestion_job(
        db,
        workspace_id=workspace_id,
        kb_id=kb_id,
        document_id=None,
        user_id=principal.user_id,
        job_type="graph_extract",
    )
    job.stats = {
        "document_ids": payload.document_ids,
        "model_id": model_id or None,
        "user_id": principal.user_id,
    }
    db.commit()
    _schedule(background, request, job.id)
    return {"job_id": job.id, "status": job.status}


@router.get("/workspaces/{workspace_id}/graph/sources/{chunk_id}")
def graph_source(
    workspace_id: str,
    chunk_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    row = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.workspace_id == workspace_id, DocumentChunk.chunk_id == chunk_id)
        .first()
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "source chunk not found")
    doc = db.get(Document, row.document_id)
    return {
        "chunk_id": row.chunk_id,
        "chunk_db_id": row.id,
        "text": row.text,
        "page": row.page,
        "section": row.section,
        "document": {"id": doc.id, "filename": doc.filename} if doc else None,
    }


# ------------------------------------------------------------------ api keys


@router.post("/workspaces/{workspace_id}/api-keys", status_code=status.HTTP_201_CREATED)
def create_api_key(
    workspace_id: str,
    payload: ApiKeyCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "admin")
    scopes = [s for s in payload.scopes if s in {"read", "write", "admin"}] or ["read"]
    plaintext, key_hash, prefix = generate_api_key()
    row = ApiKey(
        workspace_id=workspace_id,
        user_id=principal.user_id,
        name=payload.name.strip(),
        key_hash=key_hash,
        prefix=prefix,
        scopes=scopes,
        expires_at=(utcnow() + timedelta(days=payload.expires_days))
        if payload.expires_days
        else None,
    )
    db.add(row)
    audit(
        db,
        action="api_key.created",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="api_key",
        resource_id=row.id,
    )
    db.commit()
    db.refresh(row)
    out = api_key_out(row)
    out["api_key"] = plaintext  # shown exactly once, at creation
    return out


@router.get("/workspaces/{workspace_id}/api-keys")
def list_api_keys(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "admin")
    rows = (
        db.query(ApiKey)
        .filter(ApiKey.workspace_id == workspace_id)
        .order_by(ApiKey.created_at.desc())
        .all()
    )
    return [api_key_out(k) for k in rows]


@router.delete("/workspaces/{workspace_id}/api-keys/{key_id}")
def revoke_api_key(
    workspace_id: str,
    key_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "admin")
    row = db.get(ApiKey, key_id)
    if row is None or row.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "API key not found")
    row.revoked = True
    audit(
        db,
        action="api_key.revoked",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="api_key",
        resource_id=key_id,
    )
    db.commit()
    return {"detail": "API key revoked"}


# ------------------------------------------------------------------- webhooks


@router.post("/workspaces/{workspace_id}/webhooks", status_code=status.HTTP_201_CREATED)
def create_webhook(
    workspace_id: str,
    payload: WebhookCreate,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "write")
    row = Webhook(
        workspace_id=workspace_id,
        created_by=principal.user_id,
        url=payload.url,
        events=payload.events,
        encrypted_secret=encrypt_secret(payload.secret, key=settings.encryption_key())
        if payload.secret
        else None,
    )
    db.add(row)
    audit(
        db,
        action="webhook.created",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="webhook",
        resource_id=row.id,
    )
    db.commit()
    db.refresh(row)
    return webhook_out(row)


@router.get("/workspaces/{workspace_id}/webhooks")
def list_webhooks(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "admin")
    rows = (
        db.query(Webhook)
        .filter(Webhook.workspace_id == workspace_id)
        .order_by(Webhook.created_at.desc())
        .all()
    )
    return [webhook_out(w) for w in rows]


@router.delete("/workspaces/{workspace_id}/webhooks/{webhook_id}")
def delete_webhook(
    workspace_id: str,
    webhook_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "write")
    row = db.get(Webhook, webhook_id)
    if row is None or row.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "webhook not found")
    db.delete(row)
    db.commit()
    return {"detail": "webhook deleted"}


@router.get("/workspaces/{workspace_id}/webhooks/{webhook_id}/deliveries")
def list_deliveries(
    workspace_id: str,
    webhook_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    rows = (
        db.query(WebhookDelivery)
        .filter(WebhookDelivery.webhook_id == webhook_id)
        .order_by(WebhookDelivery.created_at.desc())
        .limit(100)
        .all()
    )
    return [delivery_out(d) for d in rows]


@router.post("/workspaces/{workspace_id}/webhooks/{webhook_id}/test")
def test_webhook(
    workspace_id: str,
    webhook_id: str,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "write")
    hook = db.get(Webhook, webhook_id)
    if hook is None or hook.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "webhook not found")
    from rag_studio.webhooks import deliver

    delivery = WebhookDelivery(
        webhook_id=hook.id,
        event="webhook.test",
        payload={"test": True, "workspace_id": workspace_id},
    )
    db.add(delivery)
    db.flush()
    deliver(db, settings, hook, delivery)
    db.commit()
    return delivery_out(delivery)


# ---------------------------------------------------------------- usages/audit


@router.get("/workspaces/{workspace_id}/usage")
def usage_summary(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "viewer")
    records = (
        db.query(UsageRecord)
        .filter(UsageRecord.workspace_id == workspace_id)
        .order_by(UsageRecord.created_at.desc())
        .limit(5000)
        .all()
    )
    by_operation: dict[str, dict] = {}
    by_model: dict[str, dict] = {}
    total = {"tokens": 0, "cost_usd": 0.0, "requests": 0}
    for rec in records:
        for bucket, key in ((by_operation, rec.operation), (by_model, rec.model_name or "unknown")):
            entry = bucket.setdefault(key, {"tokens": 0, "cost_usd": 0.0, "requests": 0})
            entry["tokens"] += rec.total_tokens
            entry["cost_usd"] += rec.estimated_cost_usd
            entry["requests"] += 1
        total["tokens"] += rec.total_tokens
        total["cost_usd"] += rec.estimated_cost_usd
        total["requests"] += 1
    return {
        "total": total,
        "by_operation": by_operation,
        "by_model": by_model,
        "note": "Token/cost figures are locally recorded estimates unless the provider reported usage; not authoritative billing data.",
        "records": [usage_out(r) for r in records[:200]],
    }


@router.get("/workspaces/{workspace_id}/audit-logs")
def list_audit(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "admin")
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.workspace_id == workspace_id)
        .order_by(AuditLog.created_at.desc())
        .limit(500)
        .all()
    )
    return [audit_out(a) for a in rows]


@router.post("/workspaces/{workspace_id}/export")
def export_workspace(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "admin")
    workspace = db.get(Workspace, workspace_id)
    providers = db.query(Provider).filter(Provider.workspace_id == workspace_id).all()
    kbs = db.query(KnowledgeBase).filter(KnowledgeBase.workspace_id == workspace_id).all()
    documents = db.query(Document).filter(Document.workspace_id == workspace_id).all()
    chunks = db.query(DocumentChunk).filter(DocumentChunk.workspace_id == workspace_id).all()
    # Provider credentials are deliberately excluded from exports.
    return {
        "workspace": {"id": workspace.id, "name": workspace.name, "slug": workspace.slug},
        "providers": [
            {"id": p.id, "name": p.name, "type": p.type, "base_url": p.base_url} for p in providers
        ],
        "knowledge_bases": [
            {"id": k.id, "name": k.name, "description": k.description} for k in kbs
        ],
        "documents": [
            {"id": d.id, "filename": d.filename, "sha256": d.sha256, "status": d.status}
            for d in documents
        ],
        "chunks": [
            {
                "chunk_id": c.chunk_id,
                "document_id": c.document_id,
                "page": c.page,
                "section": c.section,
                "text": c.text,
            }
            for c in chunks
        ],
    }


# ------------------------------------------------------- knowledge intelligence


def _kb_guard(db: Session, workspace_id: str, kb_id: str) -> KnowledgeBase:
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None or kb.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "knowledge base not found")
    return kb


@router.get("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/insights/contradictions")
def get_contradiction_scan(
    workspace_id: str,
    kb_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    _kb_guard(db, workspace_id, kb_id)
    return contradiction_scan(db, workspace_id, kb_id)


@router.get("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/insights/topics")
def get_topics(
    workspace_id: str,
    kb_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    _kb_guard(db, workspace_id, kb_id)
    return discover_topics(db, workspace_id, kb_id)


@router.get("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/insights/gaps")
def get_knowledge_gaps(
    workspace_id: str,
    kb_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    _kb_guard(db, workspace_id, kb_id)
    return knowledge_gaps(db, workspace_id, kb_id)


@router.get("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/insights/timeline")
def get_temporal_coverage(
    workspace_id: str,
    kb_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    _kb_guard(db, workspace_id, kb_id)
    return temporal_coverage(db, workspace_id, kb_id)


@router.post("/workspaces/{workspace_id}/insights/research-brief")
def post_research_brief(
    workspace_id: str,
    payload: ResearchBriefRequest,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    for kb_id in payload.kb_ids:
        _kb_guard(db, workspace_id, kb_id)
    settings = request.app.state.settings
    try:
        result = research_brief(
            db,
            settings,
            workspace_id=workspace_id,
            kb_ids=payload.kb_ids,
            question=payload.question,
            model_id=payload.model_id,
            user_id=principal.user_id,
        )
    except ProviderError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    audit(
        db,
        action="insights.research_brief",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="research_brief",
        resource_id=result.get("trace_id") or "",
        metadata={"sources": len(result.get("sources", []))},
    )
    db.commit()
    return result
