"""Conversations (streaming chat), pipelines, traces, direct RAG ask."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy.orm import Session

from rag_studio.deps import (
    Principal,
    audit,
    get_db,
    get_principal,
    require_scope,
    require_workspace,
)
from rag_studio.models import (
    Conversation,
    ExecutionTrace,
    Message,
    PipelineExecution,
    PipelineVersion,
    RagPipeline,
)
from rag_studio.providers import ProviderError
from rag_studio.retrieval import (
    PIPELINE_TEMPLATES,
    config_from_pipeline,
    run_rag,
    stream_run_rag,
    validate_pipeline_config,
)
from rag_studio.schemas import (
    AskRequest,
    ConversationCreate,
    MessageCreate,
    PipelineCreate,
    PipelineExecute,
    PipelineVersionCreate,
)
from rag_studio.serializers import conversation_out, message_out, pipeline_out, trace_out

router = APIRouter(tags=["chat"])


def _conversation(
    db: Session, workspace_id: str, conversation_id: str, user_id: str
) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.workspace_id != workspace_id or conv.user_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found")
    return conv


def _pipeline(db: Session, workspace_id: str, pipeline_id: str) -> RagPipeline:
    pipeline = db.get(RagPipeline, pipeline_id)
    if pipeline is None or pipeline.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "pipeline not found")
    return pipeline


def _current_config(db: Session, pipeline: RagPipeline) -> dict:
    version = (
        db.query(PipelineVersion)
        .filter(
            PipelineVersion.pipeline_id == pipeline.id,
            PipelineVersion.version == pipeline.current_version,
        )
        .one_or_none()
    )
    return dict(version.config or {}) if version else {}


def _merged_config(db, workspace_id, payload_config, pipeline_id, conversation=None) -> dict:
    cfg: dict = {}
    if conversation is not None and isinstance(conversation.settings, dict):
        cfg.update(conversation.settings.get("rag_config") or {})
    if pipeline_id:
        pipeline = _pipeline(db, workspace_id, pipeline_id)
        cfg.update(config_from_pipeline(_current_config(db, pipeline)))
    if payload_config is not None:
        cfg.update(
            {
                k: v
                for k, v in payload_config.model_dump(exclude_unset=True).items()
                if v is not None
            }
        )
    return cfg


def _abstain_text(reason: str | None) -> str:
    base = "I couldn't find sufficient evidence in the selected knowledge base to answer that confidently."
    if reason:
        base += f" ({reason})"
    return base + " Try rephrasing, or check that the relevant document has been ingested."


def _store_assistant(db, conv, outcome, user_id) -> Message:
    content = outcome.answer if not outcome.abstained else _abstain_text(outcome.abstain_reason)
    msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=content,
        citations=outcome.citations,
        trace_id=outcome.trace.id if outcome.trace else None,
        prompt_tokens=outcome.prompt_tokens,
        completion_tokens=outcome.completion_tokens,
    )
    db.add(msg)
    db.flush()
    if outcome.trace is not None:
        outcome.trace.message_id = msg.id
        outcome.trace.conversation_id = conv.id
    return msg


@router.post("/workspaces/{workspace_id}/rag/ask")
def ask_direct(
    workspace_id: str,
    payload: AskRequest,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "viewer")
    require_scope(principal, "read")
    cfg = _merged_config(db, workspace_id, payload.config, payload.pipeline_id)
    if payload.temperature is not None:
        cfg["temperature"] = payload.temperature
    kb_ids = payload.kb_ids or ([payload.kb_id] if payload.kb_id else [])
    if payload.pipeline_id and not kb_ids:
        pipeline = _pipeline(db, workspace_id, payload.pipeline_id)
        if pipeline.kb_id:
            kb_ids = [pipeline.kb_id]
    if not kb_ids:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "kb_id is required")
    try:
        outcome = run_rag(
            db,
            settings,
            workspace_id=workspace_id,
            kb_ids=kb_ids,
            query=payload.query,
            config=cfg,
            model_id=payload.model_id,
            user_id=principal.user_id,
            kind="rag",
        )
    except ProviderError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    db.commit()
    return {
        "answer": outcome.answer
        if not outcome.abstained
        else _abstain_text(outcome.abstain_reason),
        "abstained": outcome.abstained,
        "abstain_reason": outcome.abstain_reason,
        "confidence": outcome.confidence,
        "grounded": outcome.grounded,
        "citations": outcome.citations,
        "hits": outcome.trace.hits if outcome.trace else [],
        "trace_id": outcome.trace.id if outcome.trace else None,
        "model": outcome.model_name,
        "rewritten_query": outcome.rewritten_query,
        "timings_ms": outcome.timings_ms,
        "stages": outcome.stages,
    }


# -------------------------------------------------------------- conversations


@router.post("/workspaces/{workspace_id}/conversations", status_code=status.HTTP_201_CREATED)
def create_conversation(
    workspace_id: str,
    payload: ConversationCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    conv = Conversation(
        workspace_id=workspace_id,
        user_id=principal.user_id,
        kb_id=payload.kb_id,
        model_id=payload.model_id,
        title=payload.title,
        settings=payload.settings or {},
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conversation_out(conv)


@router.get("/workspaces/{workspace_id}/conversations")
def list_conversations(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "viewer")
    rows = (
        db.query(Conversation)
        .filter(
            Conversation.workspace_id == workspace_id, Conversation.user_id == principal.user_id
        )
        .order_by(Conversation.updated_at.desc())
        .limit(200)
        .all()
    )
    return [conversation_out(c) for c in rows]


@router.get("/workspaces/{workspace_id}/conversations/{conversation_id}")
def get_conversation(
    workspace_id: str,
    conversation_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    conv = _conversation(db, workspace_id, conversation_id, principal.user_id)
    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .all()
    )
    out = conversation_out(conv)
    out["messages"] = [message_out(m) for m in messages]
    return out


@router.delete("/workspaces/{workspace_id}/conversations/{conversation_id}")
def delete_conversation(
    workspace_id: str,
    conversation_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    conv = _conversation(db, workspace_id, conversation_id, principal.user_id)
    db.delete(conv)
    db.commit()
    return {"detail": "conversation deleted"}


@router.get("/workspaces/{workspace_id}/conversations/{conversation_id}/export")
def export_conversation(
    workspace_id: str,
    conversation_id: str,
    format: str = Query(default="markdown", pattern="^(markdown|json)$"),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    conv = _conversation(db, workspace_id, conversation_id, principal.user_id)
    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id)
        .order_by(Message.created_at.asc())
        .all()
    )
    if format == "json":
        return {
            "conversation": conversation_out(conv),
            "messages": [message_out(m) for m in messages],
        }
    lines = [f"# {conv.title}", ""]
    for msg in messages:
        lines.append(f"## {msg.role.capitalize()}")
        lines.append(msg.content)
        lines.append("")
    return PlainTextResponse(
        "\n".join(lines),
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{conv.id}.md"'},
    )


def _run_message(
    db, settings, principal, workspace_id, conv, payload: MessageCreate
) -> tuple[Message, Message]:
    user_msg = Message(conversation_id=conv.id, role="user", content=payload.content)
    db.add(user_msg)
    db.flush()
    kb_id = payload.kb_id or conv.kb_id
    if not kb_id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "conversation has no knowledge base selected"
        )
    cfg = _merged_config(db, workspace_id, payload.config, payload.pipeline_id, conversation=conv)
    if payload.temperature is not None:
        cfg["temperature"] = payload.temperature
    model_id = payload.model_id or conv.model_id
    try:
        outcome = run_rag(
            db,
            settings,
            workspace_id=workspace_id,
            kb_ids=[kb_id],
            query=payload.content,
            config=cfg,
            model_id=model_id,
            user_id=principal.user_id,
            kind="rag",
            conversation_id=conv.id,
        )
    except ProviderError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    assistant = _store_assistant(db, conv, outcome, principal.user_id)
    if conv.title == "New conversation":
        conv.title = payload.content.strip()[:80] or conv.title
    audit(
        db,
        action="conversation.message",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="conversation",
        resource_id=conv.id,
    )
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant)
    return user_msg, assistant


@router.post(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
    status_code=status.HTTP_201_CREATED,
)
def send_message(
    workspace_id: str,
    conversation_id: str,
    payload: MessageCreate,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    conv = _conversation(db, workspace_id, conversation_id, principal.user_id)
    user_msg, assistant = _run_message(db, settings, principal, workspace_id, conv, payload)
    trace = db.get(ExecutionTrace, assistant.trace_id or "")
    return {
        "user_message": message_out(user_msg),
        "assistant_message": message_out(assistant),
        "hits": trace.hits if trace else [],
        "trace_id": trace.id if trace else None,
        "grounded": (not trace.abstained) if trace else False,
    }


@router.post("/workspaces/{workspace_id}/conversations/{conversation_id}/messages/stream")
def send_message_stream(
    workspace_id: str,
    conversation_id: str,
    payload: MessageCreate,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    conv = _conversation(db, workspace_id, conversation_id, principal.user_id)
    kb_id = payload.kb_id or conv.kb_id
    if not kb_id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "conversation has no knowledge base selected"
        )
    cfg = _merged_config(db, workspace_id, payload.config, payload.pipeline_id, conversation=conv)
    if payload.temperature is not None:
        cfg["temperature"] = payload.temperature
    model_id = payload.model_id or conv.model_id
    user_id = principal.user_id
    factory = request.app.state.session_factory

    def generate():
        session = factory()
        try:
            user_msg = Message(
                conversation_id=conversation_id, role="user", content=payload.content
            )
            session.add(user_msg)
            session.flush()
            if conv.title == "New conversation":
                conv.title = payload.content.strip()[:80]
            hits_payload: list = []
            final: dict | None = None
            for event in stream_run_rag(
                session,
                settings,
                workspace_id=workspace_id,
                kb_ids=[kb_id],
                query=payload.content,
                config=cfg,
                model_id=model_id,
                user_id=user_id,
                conversation_id=conversation_id,
            ):
                if event.get("type") == "hits":
                    hits_payload = event.get("hits") or []
                if event.get("type") == "final":
                    final = event
                yield f"data: {json.dumps(event)}\n\n"
            if final is None:
                final = {
                    "answer": "",
                    "abstained": True,
                    "reason": "stream ended without a final answer",
                    "citations": [],
                    "hits": hits_payload,
                    "grounded": True,
                }
            answer_text = final.get("answer") or (
                _abstain_text(final.get("reason")) if final.get("abstained") else ""
            )
            trace = ExecutionTrace(
                workspace_id=workspace_id,
                kb_id=kb_id,
                conversation_id=conversation_id,
                kind="rag",
                query=payload.content,
                rewritten_query=final.get("rewritten_query"),
                strategy=str(cfg.get("strategy")),
                model_name=str(final.get("model") or ""),
                params={k: cfg.get(k) for k in ("strategy", "top_k", "rerank", "grounded_mode")},
                hits=final.get("hits") or hits_payload,
                context=final.get("context")
                or "\n\n".join(
                    f"Evidence [{h.get('chunk_id')}] | doc: {h.get('filename', '')} | page: {h.get('page')}:\n{h.get('text', '')}"
                    for h in (final.get("hits") or hits_payload)
                ),
                answer=final.get("answer") or "",
                abstained=bool(final.get("abstained")),
                error=final.get("reason") if final.get("abstained") else None,
                stages=[
                    {"stage": "stream_generate", "detail": {"grounded": final.get("grounded")}}
                ],
            )
            session.add(trace)
            session.flush()
            assistant = Message(
                conversation_id=conversation_id,
                role="assistant",
                content=answer_text,
                citations=final.get("citations") or [],
                trace_id=trace.id,
            )
            session.add(assistant)
            session.flush()
            trace.message_id = assistant.id
            session.commit()
            yield f"data: {json.dumps({'type': 'done', 'trace_id': trace.id, 'message_id': assistant.id, 'user_message_id': user_msg.id})}\n\n"
        except ProviderError as exc:
            session.rollback()
            yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"
        finally:
            session.close()

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/messages/{message_id}/regenerate",
    status_code=status.HTTP_201_CREATED,
)
def regenerate_message(
    workspace_id: str,
    conversation_id: str,
    message_id: str,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    conv = _conversation(db, workspace_id, conversation_id, principal.user_id)
    target = db.get(Message, message_id)
    if target is None or target.conversation_id != conv.id or target.role != "assistant":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "assistant message not found")
    prior_user = (
        db.query(Message)
        .filter(
            Message.conversation_id == conv.id,
            Message.role == "user",
            Message.created_at <= target.created_at,
        )
        .order_by(Message.created_at.desc(), Message.id.desc())
        .first()
    )
    if prior_user is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "no preceding user message to regenerate from"
        )
    user_msg, assistant = _run_message(
        db, settings, principal, workspace_id, conv, MessageCreate(content=prior_user.content)
    )
    return {"user_message": message_out(user_msg), "assistant_message": message_out(assistant)}


# ------------------------------------------------------------------ pipelines


@router.get("/workspaces/{workspace_id}/pipeline-templates")
def pipeline_templates(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "viewer")
    return [{"key": key, **value} for key, value in PIPELINE_TEMPLATES.items()]


@router.get("/workspaces/{workspace_id}/rag-pipelines")
def list_pipelines(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "viewer")
    rows = (
        db.query(RagPipeline)
        .filter(RagPipeline.workspace_id == workspace_id)
        .order_by(RagPipeline.created_at.desc())
        .all()
    )
    return [pipeline_out(p, _current_config(db, p)) for p in rows]


@router.post("/workspaces/{workspace_id}/rag-pipelines", status_code=status.HTTP_201_CREATED)
def create_pipeline(
    workspace_id: str,
    payload: PipelineCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    errors = validate_pipeline_config(payload.config or {})
    if errors:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, {"detail": "invalid pipeline config", "errors": errors}
        )
    template_key = (
        (payload.config or {}).get("template") if isinstance(payload.config, dict) else None
    )
    config = dict(payload.config or {})
    if template_key in PIPELINE_TEMPLATES and not config.get("components"):
        config = dict(PIPELINE_TEMPLATES[template_key]["config"])
    if not config:
        config = dict(PIPELINE_TEMPLATES["grounded_hybrid"]["config"])
    pipeline = RagPipeline(
        workspace_id=workspace_id,
        kb_id=payload.kb_id,
        created_by=principal.user_id,
        name=payload.name.strip(),
        description=payload.description,
        current_version=1,
    )
    db.add(pipeline)
    db.flush()
    db.add(
        PipelineVersion(
            pipeline_id=pipeline.id, version=1, config=config, created_by=principal.user_id
        )
    )
    audit(
        db,
        action="pipeline.created",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="rag_pipeline",
        resource_id=pipeline.id,
    )
    db.commit()
    db.refresh(pipeline)
    return pipeline_out(pipeline, config)


@router.get("/workspaces/{workspace_id}/rag-pipelines/{pipeline_id}")
def get_pipeline(
    workspace_id: str,
    pipeline_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    pipeline = _pipeline(db, workspace_id, pipeline_id)
    versions = (
        db.query(PipelineVersion)
        .filter(PipelineVersion.pipeline_id == pipeline.id)
        .order_by(PipelineVersion.version.desc())
        .all()
    )
    out = pipeline_out(pipeline, _current_config(db, pipeline))
    out["versions"] = [
        {
            "version": v.version,
            "config": v.config or {},
            "created_at": v.created_at.isoformat() if v.created_at else None,
        }
        for v in versions
    ]
    return out


@router.post(
    "/workspaces/{workspace_id}/rag-pipelines/{pipeline_id}/versions",
    status_code=status.HTTP_201_CREATED,
)
def create_pipeline_version(
    workspace_id: str,
    pipeline_id: str,
    payload: PipelineVersionCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    pipeline = _pipeline(db, workspace_id, pipeline_id)
    errors = validate_pipeline_config(payload.config or {})
    if errors:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, {"detail": "invalid pipeline config", "errors": errors}
        )
    pipeline.current_version += 1
    version = PipelineVersion(
        pipeline_id=pipeline.id,
        version=pipeline.current_version,
        config=payload.config or {},
        created_by=principal.user_id,
    )
    db.add(version)
    db.commit()
    return pipeline_out(pipeline, payload.config or {})


@router.post(
    "/workspaces/{workspace_id}/rag-pipelines/{pipeline_id}/duplicate",
    status_code=status.HTTP_201_CREATED,
)
def duplicate_pipeline(
    workspace_id: str,
    pipeline_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    source = _pipeline(db, workspace_id, pipeline_id)
    config = _current_config(db, source)
    pipeline = RagPipeline(
        workspace_id=workspace_id,
        kb_id=source.kb_id,
        created_by=principal.user_id,
        name=f"{source.name} (copy)",
        description=source.description,
        current_version=1,
    )
    db.add(pipeline)
    db.flush()
    db.add(
        PipelineVersion(
            pipeline_id=pipeline.id, version=1, config=config, created_by=principal.user_id
        )
    )
    db.commit()
    db.refresh(pipeline)
    return pipeline_out(pipeline, config)


@router.delete("/workspaces/{workspace_id}/rag-pipelines/{pipeline_id}")
def delete_pipeline(
    workspace_id: str,
    pipeline_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    pipeline = _pipeline(db, workspace_id, pipeline_id)
    db.delete(pipeline)
    db.commit()
    return {"detail": "pipeline deleted"}


@router.post("/workspaces/{workspace_id}/rag-pipelines/{pipeline_id}/execute")
def execute_pipeline(
    workspace_id: str,
    pipeline_id: str,
    payload: PipelineExecute,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    pipeline = _pipeline(db, workspace_id, pipeline_id)
    kb_id = payload.kb_id or pipeline.kb_id
    if not kb_id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "pipeline execution needs a knowledge base"
        )
    cfg = config_from_pipeline(_current_config(db, pipeline))
    execution = PipelineExecution(
        workspace_id=workspace_id,
        pipeline_id=pipeline.id,
        user_id=principal.user_id,
        status="running",
        query=payload.query,
    )
    db.add(execution)
    db.flush()
    version_row = (
        db.query(PipelineVersion)
        .filter(
            PipelineVersion.pipeline_id == pipeline.id,
            PipelineVersion.version == pipeline.current_version,
        )
        .one_or_none()
    )
    if version_row:
        execution.pipeline_version_id = version_row.id
    try:
        outcome = run_rag(
            db,
            settings,
            workspace_id=workspace_id,
            kb_ids=[kb_id],
            query=payload.query,
            config=cfg,
            model_id=payload.model_id,
            user_id=principal.user_id,
            kind="pipeline",
        )
    except ProviderError as exc:
        execution.status = "failed"
        db.commit()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    execution.status = "completed"
    execution.trace_id = outcome.trace.id if outcome.trace else None
    db.commit()
    return {
        "execution_id": execution.id,
        "answer": outcome.answer
        if not outcome.abstained
        else _abstain_text(outcome.abstain_reason),
        "abstained": outcome.abstained,
        "confidence": outcome.confidence,
        "citations": outcome.citations,
        "hits": outcome.trace.hits if outcome.trace else [],
        "trace_id": execution.trace_id,
        "model": outcome.model_name,
        "timings_ms": outcome.timings_ms,
        "stages": outcome.stages,
    }


@router.get("/workspaces/{workspace_id}/rag-pipelines/{pipeline_id}/executions")
def list_executions(
    workspace_id: str,
    pipeline_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    _pipeline(db, workspace_id, pipeline_id)
    rows = (
        db.query(PipelineExecution)
        .filter(PipelineExecution.pipeline_id == pipeline_id)
        .order_by(PipelineExecution.created_at.desc())
        .limit(100)
        .all()
    )
    return [
        {
            "id": r.id,
            "status": r.status,
            "query": r.query,
            "trace_id": r.trace_id,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


# --------------------------------------------------------------------- traces


@router.get("/workspaces/{workspace_id}/traces")
def list_traces(
    workspace_id: str,
    kind: str = "",
    kb_id: str = "",
    q: str = "",
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    query = db.query(ExecutionTrace).filter(ExecutionTrace.workspace_id == workspace_id)
    if kind:
        query = query.filter(ExecutionTrace.kind == kind)
    else:
        # Internal agent sub-steps are implementation detail; the parent agent
        # trace already links them via its stages. Listing every sub-step as a
        # top-level execution is confusing (e.g. an "abstained" duplicate).
        query = query.filter(ExecutionTrace.kind != "agent_step")
    if kb_id:
        query = query.filter(ExecutionTrace.kb_id == kb_id)
    if q:
        query = query.filter(ExecutionTrace.query.ilike(f"%{q}%"))
    rows = query.order_by(ExecutionTrace.created_at.desc()).limit(limit).all()
    return [trace_out(t) for t in rows]


@router.get("/workspaces/{workspace_id}/traces/{trace_id}")
def get_trace(
    workspace_id: str,
    trace_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    trace = db.get(ExecutionTrace, trace_id)
    if trace is None or trace.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "trace not found")
    return trace_out(trace)
