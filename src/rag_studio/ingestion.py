"""Document storage, ingestion jobs, and the background runner.

Ingestion is a persisted state machine on ``ingestion_jobs``. The API creates
jobs and schedules :func:`run_job_by_id` as a background task; the standalone
worker (``rag-studio-worker``) polls the same table, so queued work survives
restarts and can be retried from the API. Runs are idempotent per job:
re-running a job first removes its previous chunks/vectors.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from grounded.chunking import chunk_id_for
from rag_studio.chunkstrategies import chunk_parsed
from rag_studio.deps import audit
from rag_studio.models import Document, DocumentChunk, DocumentVersion, IngestionJob, KnowledgeBase
from rag_studio.parsers import ParseError, fetch_url, guess_mime, parse_bytes, sniff_format
from rag_studio.resolvers import embed_texts
from rag_studio.security import redact
from rag_studio.vectorstore import VectorStoreError, get_adapter


def safe_suffix(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    allowed = {
        ".pdf",
        ".docx",
        ".txt",
        ".md",
        ".markdown",
        ".csv",
        ".json",
        ".html",
        ".htm",
        ".zip",
    }
    return suffix if suffix in allowed else ".bin"


def store_bytes(
    settings, *, workspace_id: str, kb_id: str, document_id: str, filename: str, data: bytes
) -> Path:
    directory = Path(settings.data_dir) / "uploads" / workspace_id / kb_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{document_id}{safe_suffix(filename)}"
    path.write_bytes(data)
    return path


def create_ingestion_job(
    db: Session,
    *,
    workspace_id: str,
    kb_id: str,
    document_id: str,
    user_id: str,
    job_type: str = "ingest",
    idempotency_key: str | None = None,
) -> IngestionJob:
    key = idempotency_key or f"{job_type}:{document_id}:{uuid.uuid4().hex[:8]}"
    existing = (
        db.query(IngestionJob).filter(IngestionJob.idempotency_key == key).one_or_none()
        if idempotency_key
        else None
    )
    if existing is not None:
        return existing
    job = IngestionJob(
        workspace_id=workspace_id,
        kb_id=kb_id,
        document_id=document_id,
        type=job_type,
        status="queued",
        idempotency_key=key,
        max_attempts=3,
    )
    db.add(job)
    db.flush()
    audit(
        db,
        action=f"{job_type}.queued",
        user_id=user_id,
        workspace_id=workspace_id,
        resource_type="ingestion_job",
        resource_id=job.id,
    )
    return job


def find_duplicate(db: Session, *, kb_id: str, sha256: str) -> Document | None:
    return (
        db.query(Document)
        .filter(Document.kb_id == kb_id, Document.sha256 == sha256, Document.status != "deleted")
        .order_by(Document.created_at.desc())
        .first()
    )


def _delete_document_vectors(db: Session, settings, doc: Document) -> None:
    kb = db.get(KnowledgeBase, doc.kb_id)
    if kb is None:
        return
    try:
        adapter = get_adapter(
            kb.vector_store, qdrant_base_url=(kb.retrieval_config or {}).get("qdrant_base_url")
        )
        adapter.delete_by_document(
            db, workspace_id=doc.workspace_id, kb_id=doc.kb_id, document_id=doc.id
        )
    except Exception:
        pass
    db.flush()


def _purge_document_chunks(db: Session, settings, doc: Document) -> None:
    _delete_document_vectors(db, settings, doc)
    db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete(
        synchronize_session=False
    )
    db.flush()


def run_ingestion_once(db: Session, settings, job: IngestionJob) -> dict:
    doc = db.get(Document, job.document_id or "")
    if doc is None:
        raise ParseError("document no longer exists")
    kb = db.get(KnowledgeBase, doc.kb_id)
    if kb is None:
        raise ParseError("knowledge base no longer exists")
    version_row = (
        db.query(DocumentVersion)
        .filter(DocumentVersion.document_id == doc.id, DocumentVersion.version == doc.version)
        .order_by(DocumentVersion.created_at.desc())
        .first()
    )
    doc.status = "processing"
    doc.error = None
    db.flush()

    job.stage = "fetching"
    db.flush()
    if doc.source_url and not doc.storage_path:
        data, _content_type = fetch_url(
            doc.source_url,
            max_bytes=settings.max_upload_bytes,
            allow_private=settings.allow_private_urls,
        )
        path = store_bytes(
            settings,
            workspace_id=doc.workspace_id,
            kb_id=doc.kb_id,
            document_id=doc.id,
            filename=doc.filename,
            data=data,
        )
        doc.storage_path = str(path)
        doc.sha256 = hashlib.sha256(data).hexdigest()
        doc.size_bytes = len(data)
        if version_row is not None:
            version_row.storage_path = str(path)
            version_row.sha256 = doc.sha256
        db.flush()

    if not doc.storage_path or not Path(doc.storage_path).exists():
        raise ParseError("stored document file is missing")
    data = Path(doc.storage_path).read_bytes()
    fmt = sniff_format(data, doc.filename)
    doc.mime_type = guess_mime(fmt)

    job.stage = "extracting"
    db.flush()
    members = parse_bytes(data, doc.filename)
    parsed_docs = members  # list[(member_name, ParsedDocument)]

    job.stage = "chunking"
    job.progress = 30
    db.flush()
    chunking_cfg = dict(kb.chunking_config or {})
    strategy = str(chunking_cfg.get("strategy", "grounded"))

    def embed_fn(texts: list[str]) -> list[list[float]]:
        vectors, _model = embed_texts(
            db, settings, workspace_id=doc.workspace_id, kb=kb, texts=texts
        )
        return vectors

    all_drafts = []  # (member_name, draft)
    total_chars = 0
    for member_name, parsed in parsed_docs:
        total_chars += parsed.char_count
        drafts = chunk_parsed(
            parsed,
            doc_id=doc.id,
            strategy=strategy,
            config=chunking_cfg,
            embed_fn=embed_fn if strategy == "semantic" else None,
        )
        for draft in drafts:
            all_drafts.append((member_name, draft))
    if not all_drafts:
        raise ParseError("no chunks produced from document")

    job.stage = "embedding"
    job.progress = 50
    db.flush()
    child_indexes = [i for i, (_m, d) in enumerate(all_drafts) if d.kind == "chunk"]
    child_texts = [all_drafts[i][1].text for i in child_indexes]
    vectors, embedding_model = embed_texts(
        db, settings, workspace_id=doc.workspace_id, kb=kb, texts=child_texts
    )
    vector_by_index = {idx: vec for idx, vec in zip(child_indexes, vectors, strict=True)}

    job.stage = "storing"
    job.progress = 75
    db.flush()
    _purge_document_chunks(db, settings, doc)

    rows: list[DocumentChunk] = []
    parent_rows: dict[int, DocumentChunk] = {}
    for idx, (member_name, draft) in enumerate(all_drafts):
        metadata: dict = {"source_member": member_name}
        if member_name != doc.filename:
            metadata["archive_member"] = member_name
        row = DocumentChunk(
            workspace_id=doc.workspace_id,
            kb_id=doc.kb_id,
            document_id=doc.id,
            document_version_id=version_row.id if version_row else None,
            chunk_id=chunk_id_for(doc.id, draft.text),
            chunk_kind=draft.kind,
            parent_text=draft.parent_text,
            text=draft.text,
            title=draft.title,
            page=draft.page,
            section=draft.section,
            start_offset=draft.start,
            end_offset=draft.end,
            chunk_index=idx,
            chunk_metadata=metadata,
            embedding=vector_by_index.get(idx),
            embedding_model_id=embedding_model.id if embedding_model else None,
        )
        db.add(row)
        rows.append(row)
        if draft.kind == "parent":
            parent_rows[idx] = row
    db.flush()
    # Link children to their parent rows for provenance display.
    for idx, (_member, draft) in enumerate(all_drafts):
        if draft.kind == "chunk" and draft.parent_index is not None:
            parent_row = parent_rows.get(draft.parent_index)
            if parent_row is not None:
                rows[idx].parent_id = parent_row.id
    db.flush()

    adapter = get_adapter(
        kb.vector_store, qdrant_base_url=(kb.retrieval_config or {}).get("qdrant_base_url")
    )
    from rag_studio.vectorstore import VectorRecord

    records = [
        VectorRecord(
            chunk_db_id=row.id,
            chunk_id=row.chunk_id,
            embedding=list(row.embedding or []),
            workspace_id=doc.workspace_id,
            kb_id=doc.kb_id,
            document_id=doc.id,
            metadata={
                "document_id": doc.id,
                "source_member": (row.chunk_metadata or {}).get("source_member", doc.filename),
            },
        )
        for row in rows
        if row.embedding is not None
    ]
    try:
        stored = adapter.upsert(db, records)
    except Exception as exc:
        raise VectorStoreError(f"vector storage failed: {exc}") from exc

    job.stage = "verifying"
    db.flush()
    doc.status = "ready"
    doc.chunk_count = len(child_indexes)
    doc.char_count = total_chars
    doc.error = None
    stats = {
        "members": len(parsed_docs),
        "chunks": len(child_indexes),
        "parents": len(parent_rows),
        "vectors_stored": stored,
        "chars": total_chars,
        "strategy": strategy,
        "embedding_model_id": embedding_model.id if embedding_model else None,
    }
    db.flush()
    return stats


def run_job_by_id(session_factory, settings, job_id: str) -> None:
    """Execute one job with bounded retries. Safe to call from API background
    tasks and from the standalone polling worker."""
    db = session_factory()
    try:
        job = db.get(IngestionJob, job_id)
        if job is None or job.status in {"completed", "failed"}:
            return
        last_error: Exception | None = None
        for _attempt in range(max(1, job.max_attempts - job.attempts)):
            job.attempts += 1
            job.status = "running"
            job.error = None
            db.commit()
            try:
                if job.type == "ingest":
                    stats = run_ingestion_once(db, settings, job)
                elif job.type == "graph_extract":
                    from rag_studio.graph_service import run_graph_extraction

                    stats = run_graph_extraction(db, settings, job)
                elif job.type == "evaluation":
                    from rag_studio.evaluations import run_experiment_once

                    stats = run_experiment_once(db, settings, job)
                else:
                    raise ParseError(f"unknown job type: {job.type}")
                job.status = "completed"
                job.stage = "completed"
                job.progress = 100
                job.stats = stats
                job.error = None
                doc = db.get(Document, job.document_id or "") if job.document_id else None
                if doc is not None and job.type == "ingest":
                    pass
                db.commit()
                try:
                    from rag_studio.webhooks import dispatch_event

                    event = {
                        "ingest": "ingestion.completed",
                        "graph_extract": "graph_extract.completed",
                        "evaluation": "evaluation.completed",
                    }[job.type]
                    dispatch_event(
                        db,
                        settings,
                        workspace_id=job.workspace_id,
                        event=event,
                        payload={
                            "job_id": job.id,
                            "document_id": job.document_id,
                            "kb_id": job.kb_id,
                            "stats": stats,
                        },
                    )
                    db.commit()
                except Exception:
                    db.rollback()
                return
            except Exception as exc:
                db.rollback()
                last_error = exc
                job = db.get(IngestionJob, job_id)
                if job is None:
                    return
                doc = db.get(Document, job.document_id or "") if job.document_id else None
                if doc is not None and job.type == "ingest":
                    doc.status = "failed"
                    doc.error = redact(str(exc), [])[:2000]
                job.error = str(exc)[:2000]
                job.status = "queued" if job.attempts < job.max_attempts else "failed"
                db.commit()
                if job.status == "failed":
                    try:
                        from rag_studio.webhooks import dispatch_event

                        failed_event = {
                            "ingest": "ingestion.failed",
                            "graph_extract": "graph_extract.failed",
                            "evaluation": "evaluation.failed",
                        }.get(job.type, f"{job.type}.failed")
                        dispatch_event(
                            db,
                            settings,
                            workspace_id=job.workspace_id,
                            event=failed_event,
                            payload={
                                "job_id": job.id,
                                "document_id": job.document_id,
                                "error": str(exc)[:500],
                            },
                        )
                        db.commit()
                    except Exception:
                        db.rollback()
                    return
                time.sleep(0.05)
        if last_error is not None and job is not None:
            job.status = "failed"
            job.error = str(last_error)[:2000]
            db.commit()
    finally:
        db.close()


def delete_document_work(db: Session, settings, doc: Document) -> None:
    _purge_document_chunks(db, settings, doc)
    doc.status = "deleted"
    doc.chunk_count = 0
    db.flush()
