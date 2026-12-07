"""Knowledge bases, documents, ingestion jobs, chunk inspector."""

from __future__ import annotations

import hashlib
import json

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from rag_studio.chunkstrategies import STRATEGIES
from rag_studio.deps import (
    Principal,
    audit,
    get_db,
    get_principal,
    require_scope,
    require_workspace,
)
from rag_studio.ingestion import create_ingestion_job, find_duplicate, run_job_by_id, store_bytes
from rag_studio.models import Document, DocumentChunk, DocumentVersion, IngestionJob, KnowledgeBase
from rag_studio.parsers import ParseError, guess_mime, sniff_format, validate_upload
from rag_studio.schemas import (
    DocumentMetadataUpdate,
    KnowledgeBaseCreate,
    KnowledgeBaseUpdate,
    UrlIngestRequest,
)
from rag_studio.serializers import chunk_out, document_out, job_out, kb_out
from rag_studio.vectorstore import registry as vector_registry

router = APIRouter(tags=["knowledge"])


def _kb(db: Session, workspace_id: str, kb_id: str) -> KnowledgeBase:
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None or kb.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "knowledge base not found")
    return kb


def _doc(db: Session, workspace_id: str, kb_id: str, doc_id: str) -> Document:
    doc = db.get(Document, doc_id)
    if doc is None or doc.workspace_id != workspace_id or doc.kb_id != kb_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    return doc


def _schedule(background: BackgroundTasks, request: Request, job_id: str) -> None:
    background.add_task(
        run_job_by_id, request.app.state.session_factory, request.app.state.settings, job_id
    )


@router.get("/vector-stores")
def vector_stores(principal: Principal = Depends(get_principal)):
    return vector_registry()


@router.get("/chunking-strategies")
def chunking_strategies(principal: Principal = Depends(get_principal)):
    return {"strategies": STRATEGIES}


@router.get("/workspaces/{workspace_id}/knowledge-bases")
def list_kbs(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "viewer")
    rows = (
        db.query(KnowledgeBase)
        .filter(KnowledgeBase.workspace_id == workspace_id)
        .order_by(KnowledgeBase.created_at.desc())
        .all()
    )
    return [kb_out(k) for k in rows]


@router.post("/workspaces/{workspace_id}/knowledge-bases", status_code=status.HTTP_201_CREATED)
def create_kb(
    workspace_id: str,
    payload: KnowledgeBaseCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    strategy = str((payload.chunking_config or {}).get("strategy", "grounded"))
    if strategy not in STRATEGIES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"unknown chunking strategy: {strategy}")
    if payload.vector_store == "chroma":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "chroma adapter is not enabled; use local_exact, pgvector, faiss or qdrant",
        )
    kb = KnowledgeBase(
        workspace_id=workspace_id,
        created_by=principal.user_id,
        name=payload.name.strip(),
        description=payload.description,
        embedding_model_id=payload.embedding_model_id,
        vector_store=payload.vector_store,
        chunking_config=payload.chunking_config or {},
        retrieval_config=payload.retrieval_config or {},
        kb_metadata=payload.metadata or {},
    )
    db.add(kb)
    audit(
        db,
        action="knowledge_base.created",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="knowledge_base",
        resource_id=kb.id,
    )
    db.commit()
    db.refresh(kb)
    return kb_out(kb)


@router.get("/workspaces/{workspace_id}/knowledge-bases/{kb_id}")
def get_kb(
    workspace_id: str,
    kb_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    return kb_out(_kb(db, workspace_id, kb_id))


@router.patch("/workspaces/{workspace_id}/knowledge-bases/{kb_id}")
def update_kb(
    workspace_id: str,
    kb_id: str,
    payload: KnowledgeBaseUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    kb = _kb(db, workspace_id, kb_id)
    for field_name in (
        "name",
        "description",
        "embedding_model_id",
        "vector_store",
        "chunking_config",
        "retrieval_config",
    ):
        value = getattr(payload, field_name)
        if value is not None:
            setattr(kb, field_name, value)
    if payload.metadata is not None:
        kb.kb_metadata = payload.metadata
    audit(
        db,
        action="knowledge_base.updated",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="knowledge_base",
        resource_id=kb.id,
    )
    db.commit()
    db.refresh(kb)
    return kb_out(kb)


@router.delete("/workspaces/{workspace_id}/knowledge-bases/{kb_id}")
def delete_kb(
    workspace_id: str,
    kb_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "write")
    kb = _kb(db, workspace_id, kb_id)
    db.delete(kb)
    audit(
        db,
        action="knowledge_base.deleted",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="knowledge_base",
        resource_id=kb_id,
    )
    db.commit()
    return {"detail": "knowledge base deleted"}


@router.get("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/vector-info")
def vector_info(
    workspace_id: str,
    kb_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    kb = _kb(db, workspace_id, kb_id)
    from rag_studio.vectorstore import get_adapter

    adapter = get_adapter(
        kb.vector_store, qdrant_base_url=(kb.retrieval_config or {}).get("qdrant_base_url")
    )
    try:
        info = adapter.info(db, workspace_id=workspace_id, kb_id=kb.id)
    except Exception as exc:
        info = {"name": kb.vector_store, "error": str(exc)[:300]}
    return {"adapter": kb.vector_store, "capabilities": adapter.capabilities(), "info": info}


# ------------------------------------------------------------------ documents


def _create_document(
    db, settings, *, workspace_id, kb, principal, filename, data, metadata, source_url=None
):
    fmt = sniff_format(data, filename) if data else "text"
    sha = (
        hashlib.sha256(data).hexdigest()
        if data
        else hashlib.sha256(source_url.encode()).hexdigest()
    )
    doc = Document(
        workspace_id=workspace_id,
        kb_id=kb.id,
        uploaded_by=principal.user_id,
        filename=filename,
        mime_type=guess_mime(fmt),
        size_bytes=len(data),
        sha256=sha,
        source_url=source_url,
        status="queued",
        version=1,
        doc_metadata=metadata or {},
    )
    db.add(doc)
    db.flush()
    if data:
        path = store_bytes(
            settings,
            workspace_id=workspace_id,
            kb_id=kb.id,
            document_id=doc.id,
            filename=filename,
            data=data,
        )
        doc.storage_path = str(path)
    version = DocumentVersion(
        document_id=doc.id,
        version=1,
        sha256=sha,
        storage_path=doc.storage_path,
        source_url=source_url,
        chunking_config=dict(kb.chunking_config or {}),
    )
    db.add(version)
    db.flush()
    job = create_ingestion_job(
        db,
        workspace_id=workspace_id,
        kb_id=kb.id,
        document_id=doc.id,
        user_id=principal.user_id,
        idempotency_key=f"ingest:{doc.id}:v1:{sha[:16]}",
    )
    audit(
        db,
        action="document.uploaded",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="document",
        resource_id=doc.id,
        metadata={"filename": filename},
    )
    db.commit()
    db.refresh(doc)
    db.refresh(job)
    return doc, job


@router.post(
    "/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents",
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document(
    workspace_id: str,
    kb_id: str,
    background: BackgroundTasks,
    request: Request,
    file: UploadFile = File(...),
    allow_duplicate: bool = Query(default=False),
    metadata_json: str = Form(default="{}"),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    kb = _kb(db, workspace_id, kb_id)
    data = await file.read()
    try:
        validate_upload(data, file.filename or "", max_bytes=settings.max_upload_bytes)
    except ParseError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    sha = hashlib.sha256(data).hexdigest()
    if not allow_duplicate:
        duplicate = find_duplicate(db, kb_id=kb.id, sha256=sha)
        if duplicate is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {
                    "detail": "duplicate document content",
                    "duplicate_document_id": duplicate.id,
                    "filename": duplicate.filename,
                },
            )
    try:
        metadata = json.loads(metadata_json or "{}")
    except Exception:
        metadata = {}
    doc, job = _create_document(
        db,
        settings,
        workspace_id=workspace_id,
        kb=kb,
        principal=principal,
        filename=file.filename or "upload",
        data=data,
        metadata=metadata,
    )
    _schedule(background, request, job.id)
    return {"document": document_out(doc), "job": job_out(job)}


@router.post(
    "/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents/url",
    status_code=status.HTTP_202_ACCEPTED,
)
def ingest_url(
    workspace_id: str,
    kb_id: str,
    payload: UrlIngestRequest,
    background: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    kb = _kb(db, workspace_id, kb_id)
    from rag_studio.parsers import assert_url_safe

    try:
        assert_url_safe(payload.url, allow_private=settings.allow_private_urls)
    except ParseError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    filename = payload.filename or (
        payload.url.rstrip("/").rsplit("/", 1)[-1] or "url-document.html"
    )
    doc, job = _create_document(
        db,
        settings,
        workspace_id=workspace_id,
        kb=kb,
        principal=principal,
        filename=filename,
        data=b"",
        metadata=payload.doc_metadata,
        source_url=payload.url,
    )
    _schedule(background, request, job.id)
    return {"document": document_out(doc), "job": job_out(job)}


@router.get("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents")
def list_documents(
    workspace_id: str,
    kb_id: str,
    q: str = "",
    status_filter: str = "",
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    _kb(db, workspace_id, kb_id)
    query = db.query(Document).filter(
        Document.workspace_id == workspace_id, Document.kb_id == kb_id
    )
    if status_filter:
        query = query.filter(Document.status == status_filter)
    if q:
        query = query.filter(Document.filename.ilike(f"%{q}%"))
    rows = query.order_by(Document.created_at.desc()).all()
    return [document_out(d) for d in rows]


@router.get("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents/{doc_id}")
def get_document(
    workspace_id: str,
    kb_id: str,
    doc_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    return document_out(_doc(db, workspace_id, kb_id, doc_id))


@router.patch("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents/{doc_id}/metadata")
def update_document_metadata(
    workspace_id: str,
    kb_id: str,
    doc_id: str,
    payload: DocumentMetadataUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    doc = _doc(db, workspace_id, kb_id, doc_id)
    if payload.filename:
        doc.filename = payload.filename.strip()
    if payload.doc_metadata is not None:
        doc.doc_metadata = payload.doc_metadata
    db.commit()
    db.refresh(doc)
    return document_out(doc)


@router.delete("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents/{doc_id}")
def delete_document(
    workspace_id: str,
    kb_id: str,
    doc_id: str,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    doc = _doc(db, workspace_id, kb_id, doc_id)
    from rag_studio.ingestion import delete_document_work

    delete_document_work(db, settings, doc)
    audit(
        db,
        action="document.deleted",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="document",
        resource_id=doc.id,
    )
    db.commit()
    return {"detail": "document deleted; its chunks are no longer retrievable"}


@router.post(
    "/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents/{doc_id}/replace",
    status_code=status.HTTP_202_ACCEPTED,
)
async def replace_document(
    workspace_id: str,
    kb_id: str,
    doc_id: str,
    background: BackgroundTasks,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    kb = _kb(db, workspace_id, kb_id)
    doc = _doc(db, workspace_id, kb_id, doc_id)
    data = await file.read()
    try:
        validate_upload(data, file.filename or "", max_bytes=settings.max_upload_bytes)
    except ParseError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    sha = hashlib.sha256(data).hexdigest()
    doc.version += 1
    doc.filename = file.filename or doc.filename
    doc.sha256 = sha
    doc.size_bytes = len(data)
    doc.source_url = None
    doc.status = "queued"
    doc.error = None
    doc.chunk_count = 0
    path = store_bytes(
        settings,
        workspace_id=workspace_id,
        kb_id=kb.id,
        document_id=doc.id,
        filename=doc.filename,
        data=data,
    )
    doc.storage_path = str(path)
    db.add(
        DocumentVersion(
            document_id=doc.id,
            version=doc.version,
            sha256=sha,
            storage_path=str(path),
            chunking_config=dict(kb.chunking_config or {}),
        )
    )
    db.flush()
    job = create_ingestion_job(
        db,
        workspace_id=workspace_id,
        kb_id=kb.id,
        document_id=doc.id,
        user_id=principal.user_id,
        idempotency_key=f"ingest:{doc.id}:v{doc.version}:{sha[:16]}",
    )
    audit(
        db,
        action="document.replaced",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="document",
        resource_id=doc.id,
        metadata={"version": doc.version},
    )
    db.commit()
    _schedule(background, request, job.id)
    return {"document": document_out(doc), "job": job_out(job), "version": doc.version}


@router.post(
    "/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents/{doc_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_document(
    workspace_id: str,
    kb_id: str,
    doc_id: str,
    background: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    doc = _doc(db, workspace_id, kb_id, doc_id)
    doc.status = "queued"
    doc.error = None
    job = create_ingestion_job(
        db,
        workspace_id=workspace_id,
        kb_id=doc.kb_id,
        document_id=doc.id,
        user_id=principal.user_id,
    )
    db.commit()
    _schedule(background, request, job.id)
    return {"document": document_out(doc), "job": job_out(job)}


@router.get("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents/{doc_id}/preview")
def preview_document(
    workspace_id: str,
    kb_id: str,
    doc_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    doc = _doc(db, workspace_id, kb_id, doc_id)
    chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.document_id == doc.id, DocumentChunk.chunk_kind != "parent")
        .order_by(DocumentChunk.chunk_index.asc())
        .limit(100)
        .all()
    )
    return {
        "document": document_out(doc),
        "chunks": [chunk_out(c) for c in chunks],
        "text_preview": "\n\n".join(c.text for c in chunks)[:20000],
    }


@router.get("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents/{doc_id}/chunks")
def list_chunks(
    workspace_id: str,
    kb_id: str,
    doc_id: str,
    q: str = "",
    kind: str = "",
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    doc = _doc(db, workspace_id, kb_id, doc_id)
    query = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id)
    if kind:
        query = query.filter(DocumentChunk.chunk_kind == kind)
    if q:
        query = query.filter(DocumentChunk.text.ilike(f"%{q}%"))
    total = query.count()
    rows = query.order_by(DocumentChunk.chunk_index.asc()).offset(offset).limit(limit).all()
    return {"items": [chunk_out(c) for c in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/workspaces/{workspace_id}/knowledge-bases/{kb_id}/chunks/{chunk_db_id}")
def get_chunk(
    workspace_id: str,
    kb_id: str,
    chunk_db_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    _kb(db, workspace_id, kb_id)
    row = db.get(DocumentChunk, chunk_db_id)
    if row is None or row.workspace_id != workspace_id or row.kb_id != kb_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "chunk not found")
    doc = db.get(Document, row.document_id)
    out = chunk_out(row)
    out["document"] = document_out(doc) if doc else None
    return out


# ----------------------------------------------------------------------- jobs


@router.get("/workspaces/{workspace_id}/ingestion-jobs")
def list_jobs(
    workspace_id: str,
    status_filter: str = "",
    job_type: str = "",
    document_id: str = "",
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    query = db.query(IngestionJob).filter(IngestionJob.workspace_id == workspace_id)
    if status_filter:
        query = query.filter(IngestionJob.status == status_filter)
    if job_type:
        query = query.filter(IngestionJob.type == job_type)
    if document_id:
        query = query.filter(IngestionJob.document_id == document_id)
    rows = query.order_by(IngestionJob.created_at.desc()).limit(200).all()
    return [job_out(j) for j in rows]


@router.post(
    "/workspaces/{workspace_id}/ingestion-jobs/{job_id}/retry", status_code=status.HTTP_202_ACCEPTED
)
def retry_job(
    workspace_id: str,
    job_id: str,
    background: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "member")
    require_scope(principal, "write")
    job = db.get(IngestionJob, job_id)
    if job is None or job.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    if job.status not in {"failed", "queued"}:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"job in status {job.status} cannot be retried"
        )
    job.status = "queued"
    job.attempts = 0
    job.error = None
    db.commit()
    _schedule(background, request, job.id)
    return job_out(job)
