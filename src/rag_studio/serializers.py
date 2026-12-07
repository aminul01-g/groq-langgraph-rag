"""Model -> API dict conversion. Secrets never leave through here."""

from __future__ import annotations


def _ts(value):
    return value.isoformat() if value is not None else None


def user_out(u) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "created_at": _ts(u.created_at)}


def workspace_out(ws) -> dict:
    return {
        "id": ws.id,
        "name": ws.name,
        "slug": ws.slug,
        "owner_id": ws.owner_id,
        "created_at": _ts(ws.created_at),
    }


def member_out(m, user=None) -> dict:
    return {
        "id": m.id,
        "workspace_id": m.workspace_id,
        "user_id": m.user_id,
        "role": m.role,
        "email": user.email if user else None,
        "name": user.name if user else None,
    }


def provider_out(p) -> dict:
    has_key = bool(p.encrypted_api_key)
    return {
        "id": p.id,
        "workspace_id": p.workspace_id,
        "name": p.name,
        "type": p.type,
        "base_url": p.base_url,
        "api_key_set": has_key,
        "timeout_s": p.timeout_s,
        "config": p.config or {},
        "created_at": _ts(p.created_at),
    }


def model_out(m) -> dict:
    return {
        "id": m.id,
        "workspace_id": m.workspace_id,
        "provider_id": m.provider_id,
        "model_id": m.model_id,
        "display_name": m.display_name,
        "role": m.role,
        "dim": m.dim,
        "capabilities": m.capabilities or {},
        "params": m.params or {},
        "is_default": m.is_default,
        "enabled": m.enabled,
    }


def kb_out(kb) -> dict:
    return {
        "id": kb.id,
        "workspace_id": kb.workspace_id,
        "name": kb.name,
        "description": kb.description,
        "embedding_model_id": kb.embedding_model_id,
        "vector_store": kb.vector_store,
        "chunking_config": kb.chunking_config or {},
        "retrieval_config": kb.retrieval_config or {},
        "metadata": kb.kb_metadata or {},
        "created_at": _ts(kb.created_at),
    }


def document_out(d) -> dict:
    return {
        "id": d.id,
        "workspace_id": d.workspace_id,
        "kb_id": d.kb_id,
        "filename": d.filename,
        "mime_type": d.mime_type,
        "size_bytes": d.size_bytes,
        "sha256": d.sha256,
        "source_url": d.source_url,
        "status": d.status,
        "version": d.version,
        "chunk_count": d.chunk_count,
        "char_count": d.char_count,
        "error": d.error,
        "metadata": d.doc_metadata or {},
        "created_at": _ts(d.created_at),
        "updated_at": _ts(d.updated_at),
    }


def job_out(j) -> dict:
    return {
        "id": j.id,
        "workspace_id": j.workspace_id,
        "kb_id": j.kb_id,
        "document_id": j.document_id,
        "type": j.type,
        "status": j.status,
        "stage": j.stage,
        "progress": j.progress,
        "attempts": j.attempts,
        "error": j.error,
        "stats": j.stats or {},
        "created_at": _ts(j.created_at),
        "updated_at": _ts(j.updated_at),
    }


def chunk_out(c, *, text_preview: int | None = None) -> dict:
    text = c.text if text_preview is None else c.text[:text_preview]
    return {
        "id": c.id,
        "chunk_id": c.chunk_id,
        "document_id": c.document_id,
        "kb_id": c.kb_id,
        "kind": c.chunk_kind,
        "text": text,
        "title": c.title,
        "page": c.page,
        "section": c.section,
        "start": c.start_offset,
        "end": c.end_offset,
        "index": c.chunk_index,
        "has_embedding": c.embedding is not None,
        "embedding_model_id": c.embedding_model_id,
        "metadata": c.chunk_metadata or {},
        "parent_text_preview": (c.parent_text[:300] if c.parent_text else None),
    }


def conversation_out(c) -> dict:
    return {
        "id": c.id,
        "workspace_id": c.workspace_id,
        "kb_id": c.kb_id,
        "model_id": c.model_id,
        "title": c.title,
        "settings": c.settings or {},
        "created_at": _ts(c.created_at),
        "updated_at": _ts(c.updated_at),
    }


def message_out(m) -> dict:
    return {
        "id": m.id,
        "conversation_id": m.conversation_id,
        "role": m.role,
        "content": m.content,
        "citations": m.citations or [],
        "trace_id": m.trace_id,
        "prompt_tokens": m.prompt_tokens,
        "completion_tokens": m.completion_tokens,
        "created_at": _ts(m.created_at),
    }


def pipeline_out(p, version_config=None) -> dict:
    return {
        "id": p.id,
        "workspace_id": p.workspace_id,
        "kb_id": p.kb_id,
        "name": p.name,
        "description": p.description,
        "current_version": p.current_version,
        "config": version_config or {},
        "created_at": _ts(p.created_at),
    }


def trace_out(t) -> dict:
    return {
        "id": t.id,
        "workspace_id": t.workspace_id,
        "kb_id": t.kb_id,
        "conversation_id": t.conversation_id,
        "message_id": t.message_id,
        "kind": t.kind,
        "query": t.query,
        "rewritten_query": t.rewritten_query,
        "strategy": t.strategy,
        "provider_id": t.provider_id,
        "model_id": t.model_id,
        "model_name": t.model_name,
        "params": t.params or {},
        "hits": t.hits or [],
        "context": t.context,
        "answer": t.answer,
        "abstained": t.abstained,
        "timings_ms": t.timings_ms or {},
        "prompt_tokens": t.prompt_tokens,
        "completion_tokens": t.completion_tokens,
        "estimated_cost_usd": t.estimated_cost_usd,
        "error": t.error,
        "stages": t.stages or [],
        "created_at": _ts(t.created_at),
    }


def dataset_out(d) -> dict:
    return {
        "id": d.id,
        "workspace_id": d.workspace_id,
        "name": d.name,
        "description": d.description,
        "version": d.version,
        "created_at": _ts(d.created_at),
    }


def case_out(c) -> dict:
    return {
        "id": c.id,
        "dataset_id": c.dataset_id,
        "question": c.question,
        "reference_answer": c.reference_answer,
        "relevant_chunk_ids": c.relevant_chunk_ids or [],
        "relevant_doc_ids": c.relevant_doc_ids or [],
        "metadata": c.case_metadata or {},
    }


def experiment_out(e) -> dict:
    return {
        "id": e.id,
        "workspace_id": e.workspace_id,
        "dataset_id": e.dataset_id,
        "name": e.name,
        "kb_id": e.kb_id,
        "pipeline_id": e.pipeline_id,
        "config": e.config or {},
        "status": e.status,
        "source": e.source,
        "metrics": e.metrics or {},
        "error": e.error,
        "created_at": _ts(e.created_at),
        "updated_at": _ts(e.updated_at),
    }


def result_out(r) -> dict:
    return {
        "id": r.id,
        "experiment_id": r.experiment_id,
        "case_id": r.case_id,
        "metrics": r.metrics or {},
        "retrieved": r.retrieved or [],
        "answer": r.answer,
        "latency_ms": r.latency_ms,
    }


def api_key_out(k) -> dict:
    return {
        "id": k.id,
        "workspace_id": k.workspace_id,
        "name": k.name,
        "prefix": k.prefix,
        "scopes": k.scopes or [],
        "last_used_at": _ts(k.last_used_at),
        "expires_at": _ts(k.expires_at),
        "revoked": k.revoked,
        "created_at": _ts(k.created_at),
    }


def webhook_out(w) -> dict:
    return {
        "id": w.id,
        "workspace_id": w.workspace_id,
        "url": w.url,
        "events": w.events or [],
        "active": w.active,
        "secret_set": bool(w.encrypted_secret),
        "created_at": _ts(w.created_at),
    }


def delivery_out(d) -> dict:
    return {
        "id": d.id,
        "webhook_id": d.webhook_id,
        "event": d.event,
        "payload": d.payload or {},
        "status": d.status,
        "response_code": d.response_code,
        "error": d.error,
        "attempts": d.attempts,
        "created_at": _ts(d.created_at),
    }


def usage_out(u) -> dict:
    return {
        "id": u.id,
        "workspace_id": u.workspace_id,
        "provider_id": u.provider_id,
        "model_name": u.model_name,
        "operation": u.operation,
        "prompt_tokens": u.prompt_tokens,
        "completion_tokens": u.completion_tokens,
        "total_tokens": u.total_tokens,
        "estimated_cost_usd": u.estimated_cost_usd,
        "estimated": u.estimated,
        "latency_ms": u.latency_ms,
        "created_at": _ts(u.created_at),
    }


def audit_out(a) -> dict:
    return {
        "id": a.id,
        "workspace_id": a.workspace_id,
        "user_id": a.user_id,
        "action": a.action,
        "resource_type": a.resource_type,
        "resource_id": a.resource_id,
        "metadata": a.audit_metadata or {},
        "created_at": _ts(a.created_at),
    }
