"""Vector-storage abstraction with tenant-isolated adapters.

Adapters: ``local_exact`` (portable default — cosine over rows in the app DB,
filtered by workspace/KB), ``pgvector`` (per-KB tables on PostgreSQL),
``qdrant`` (REST), ``faiss`` (in-memory index built from stored vectors when
faiss-cpu is installed). ``chroma`` is registered explicitly as unsupported
with setup guidance rather than a silent no-op. Every search is scoped by
workspace and knowledge base; cross-tenant vectors are structurally
unreachable.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import httpx
from sqlalchemy import delete, select, text


class VectorStoreError(RuntimeError):
    pass


class UnsupportedVectorStore(VectorStoreError):
    pass


@dataclass
class VectorRecord:
    chunk_db_id: str
    chunk_id: str  # content-addressed id
    embedding: list[float]
    workspace_id: str
    kb_id: str
    document_id: str
    metadata: dict = field(default_factory=dict)


@dataclass
class VectorHit:
    chunk_db_id: str
    chunk_id: str
    score: float
    rank: int
    metadata: dict = field(default_factory=dict)


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _matches(metadata: dict, filters: dict | None) -> bool:
    if not filters:
        return True
    for key, expected in filters.items():
        actual = metadata.get(key)
        if isinstance(expected, (list, tuple, set)):
            if actual not in expected:
                return False
        elif actual != expected:
            return False
    return True


class LocalExactAdapter:
    name = "local_exact"

    def capabilities(self) -> dict:
        return {
            "search": True,
            "metadata_filter": True,
            "batch_upsert": True,
            "delete_by_document": True,
            "update": True,
            "approximate": False,
            "requires_install": "",
        }

    def create_collection(self, session, *, workspace_id: str, kb_id: str, dim: int) -> dict:
        return {
            "name": f"kb_{kb_id}",
            "dim": dim,
            "count": self.info(session, workspace_id=workspace_id, kb_id=kb_id)["count"],
        }

    def upsert(self, session, records: list[VectorRecord]) -> int:
        from rag_studio.models import DocumentChunk

        count = 0
        for rec in records:
            row = session.get(DocumentChunk, rec.chunk_db_id)
            if row is None or row.workspace_id != rec.workspace_id or row.kb_id != rec.kb_id:
                raise VectorStoreError("vector record does not belong to the scoped chunk set")
            row.embedding = rec.embedding
            count += 1
        session.flush()
        return count

    def delete_by_document(
        self, session, *, workspace_id: str, kb_id: str, document_id: str
    ) -> int:
        from rag_studio.models import DocumentChunk

        rows = session.scalars(
            select(DocumentChunk).where(
                DocumentChunk.workspace_id == workspace_id,
                DocumentChunk.kb_id == kb_id,
                DocumentChunk.document_id == document_id,
            )
        ).all()
        for row in rows:
            row.embedding = None
        session.flush()
        return len(rows)

    def delete_by_ids(
        self, session, *, workspace_id: str, kb_id: str, chunk_db_ids: list[str]
    ) -> int:
        from rag_studio.models import DocumentChunk

        stmt = delete(DocumentChunk).where(
            DocumentChunk.workspace_id == workspace_id,
            DocumentChunk.kb_id == kb_id,
            DocumentChunk.id.in_(chunk_db_ids),
        )
        return int(session.execute(stmt).rowcount or 0)

    def search(
        self,
        session,
        query_vector: list[float],
        *,
        workspace_id: str,
        kb_id: str,
        k: int = 10,
        filters: dict | None = None,
        threshold: float | None = None,
    ) -> list[VectorHit]:
        from rag_studio.models import DocumentChunk

        rows = session.scalars(
            select(DocumentChunk).where(
                DocumentChunk.workspace_id == workspace_id,
                DocumentChunk.kb_id == kb_id,
                DocumentChunk.embedding.is_not(None),
                DocumentChunk.chunk_kind != "parent",
            )
        ).all()
        scored = []
        for row in rows:
            meta = row.chunk_metadata or {}
            meta = {**meta, "document_id": row.document_id, "chunk_db_id": row.id}
            if not _matches(meta, filters):
                continue
            score = _cosine(query_vector, list(row.embedding or []))
            if threshold is not None and score < threshold:
                continue
            scored.append((score, row, meta))
        scored.sort(key=lambda t: t[0], reverse=True)
        return [
            VectorHit(
                chunk_db_id=row.id, chunk_id=row.chunk_id, score=float(score), rank=i, metadata=meta
            )
            for i, (score, row, meta) in enumerate(scored[:k], start=1)
        ]

    def info(self, session, *, workspace_id: str, kb_id: str) -> dict:
        from rag_studio.models import DocumentChunk

        rows = session.scalars(
            select(DocumentChunk.embedding).where(
                DocumentChunk.workspace_id == workspace_id,
                DocumentChunk.kb_id == kb_id,
                DocumentChunk.embedding.is_not(None),
            )
        ).all()
        dim = len(rows[0]) if rows else 0
        return {"name": f"kb_{kb_id}", "count": len(rows), "dim": dim, "adapter": self.name}


def _pg_table(kb_id: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_]", "", kb_id)
    return f"vec_{clean}"


class PgVectorAdapter:
    """Per-KB pgvector tables. Requires PostgreSQL with the pgvector extension."""

    name = "pgvector"

    def capabilities(self) -> dict:
        return {
            "search": True,
            "metadata_filter": True,
            "batch_upsert": True,
            "delete_by_document": True,
            "update": True,
            "approximate": False,
            "requires_install": "",
        }

    def _ensure(self, session, kb_id: str, dim: int) -> str:
        if session.bind is None or session.bind.dialect.name != "postgresql":
            raise UnsupportedVectorStore("pgvector adapter requires a PostgreSQL database")
        table = _pg_table(kb_id)
        session.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        session.execute(
            text(
                f'CREATE TABLE IF NOT EXISTS "{table}" ('
                "chunk_db_id TEXT PRIMARY KEY, chunk_id TEXT NOT NULL, workspace_id TEXT NOT NULL, "
                f"kb_id TEXT NOT NULL, document_id TEXT NOT NULL, embedding vector({int(dim)}) NOT NULL, metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb)"
            )
        )
        session.execute(
            text(f'CREATE INDEX IF NOT EXISTS "{table}_ws_idx" ON "{table}" (workspace_id, kb_id)')
        )
        return table

    def create_collection(self, session, *, workspace_id: str, kb_id: str, dim: int) -> dict:
        table = self._ensure(session, kb_id, dim)
        return {
            "name": table,
            "dim": dim,
            "count": self.info(session, workspace_id=workspace_id, kb_id=kb_id)["count"],
        }

    def upsert(self, session, records: list[VectorRecord]) -> int:
        if not records:
            return 0
        dim = len(records[0].embedding)
        table = self._ensure(session, records[0].kb_id, dim)
        for rec in records:
            vec = "[" + ",".join(repr(float(x)) for x in rec.embedding) + "]"
            session.execute(
                text(
                    f'INSERT INTO "{table}" (chunk_db_id, chunk_id, workspace_id, kb_id, document_id, embedding, metadata) '
                    "VALUES (:cid, :chunk, :ws, :kb, :doc, CAST(:vec AS vector), CAST(:meta AS jsonb)) "
                    "ON CONFLICT (chunk_db_id) DO UPDATE SET embedding = EXCLUDED.embedding, metadata = EXCLUDED.metadata"
                ),
                {
                    "cid": rec.chunk_db_id,
                    "chunk": rec.chunk_id,
                    "ws": rec.workspace_id,
                    "kb": rec.kb_id,
                    "doc": rec.document_id,
                    "vec": vec,
                    "meta": _json(rec.metadata),
                },
            )
        session.flush()
        return len(records)

    def delete_by_document(
        self, session, *, workspace_id: str, kb_id: str, document_id: str
    ) -> int:
        table = _pg_table(kb_id)
        result = session.execute(
            text(
                f'DELETE FROM "{table}" WHERE workspace_id=:ws AND kb_id=:kb AND document_id=:doc'
            ),
            {"ws": workspace_id, "kb": kb_id, "doc": document_id},
        )
        return int(result.rowcount or 0)

    def delete_by_ids(
        self, session, *, workspace_id: str, kb_id: str, chunk_db_ids: list[str]
    ) -> int:
        table = _pg_table(kb_id)
        result = session.execute(
            text(
                f'DELETE FROM "{table}" WHERE workspace_id=:ws AND kb_id=:kb AND chunk_db_id = ANY(:ids)'
            ),
            {"ws": workspace_id, "kb": kb_id, "ids": chunk_db_ids},
        )
        return int(result.rowcount or 0)

    def search(
        self,
        session,
        query_vector: list[float],
        *,
        workspace_id: str,
        kb_id: str,
        k: int = 10,
        filters: dict | None = None,
        threshold: float | None = None,
    ) -> list[VectorHit]:
        table = self._ensure(session, kb_id, len(query_vector))
        vec = "[" + ",".join(repr(float(x)) for x in query_vector) + "]"
        sql = (
            f'SELECT chunk_db_id, chunk_id, 1 - (embedding <=> CAST(:vec AS vector)) AS score, metadata FROM "{table}" '
            "WHERE workspace_id=:ws AND kb_id=:kb"
        )
        params: dict = {"vec": vec, "ws": workspace_id, "kb": kb_id, "k": k}
        if filters:
            sql += " AND metadata @> CAST(:filt AS jsonb)"
            params["filt"] = _json(filters)
        if threshold is not None:
            sql += " AND (1 - (embedding <=> CAST(:vec AS vector))) >= :thr"
            params["thr"] = threshold
        sql += " ORDER BY embedding <=> CAST(:vec AS vector) LIMIT :k"
        rows = session.execute(text(sql), params).fetchall()
        return [
            VectorHit(
                chunk_db_id=r[0], chunk_id=r[1], score=float(r[2]), rank=i, metadata=r[3] or {}
            )
            for i, r in enumerate(rows, start=1)
        ]

    def info(self, session, *, workspace_id: str, kb_id: str) -> dict:
        if session.bind is None or session.bind.dialect.name != "postgresql":
            return {
                "name": _pg_table(kb_id),
                "count": 0,
                "dim": 0,
                "adapter": self.name,
                "available": False,
            }
        table = _pg_table(kb_id)
        exists = session.execute(text("SELECT to_regclass(:t)"), {"t": table}).scalar()
        if not exists:
            return {"name": table, "count": 0, "dim": 0, "adapter": self.name, "available": True}
        count = session.execute(
            text(f'SELECT COUNT(*) FROM "{table}" WHERE workspace_id=:ws'), {"ws": workspace_id}
        ).scalar()
        return {
            "name": table,
            "count": int(count or 0),
            "dim": 0,
            "adapter": self.name,
            "available": True,
        }


def _json(value: dict) -> str:
    import json

    return json.dumps(value)


class FaissAdapter:
    """Exact flat FAISS index rebuilt from stored vectors (optional dep)."""

    name = "faiss"

    def __init__(self):
        try:
            import faiss  # noqa: F401
        except Exception as exc:
            raise UnsupportedVectorStore(
                "faiss adapter needs the faiss-cpu package (`pip install faiss-cpu`); use local_exact otherwise"
            ) from exc
        self._indexes: dict[str, object] = {}

    def capabilities(self) -> dict:
        return {
            "search": True,
            "metadata_filter": True,
            "batch_upsert": True,
            "delete_by_document": True,
            "update": True,
            "approximate": False,
            "requires_install": "",
        }

    def _build(self, session, workspace_id: str, kb_id: str):
        import faiss
        import numpy as np

        from rag_studio.models import DocumentChunk

        key = f"{workspace_id}:{kb_id}"
        rows = session.scalars(
            select(DocumentChunk).where(
                DocumentChunk.workspace_id == workspace_id,
                DocumentChunk.kb_id == kb_id,
                DocumentChunk.embedding.is_not(None),
                DocumentChunk.chunk_kind != "parent",
            )
        ).all()
        if not rows:
            self._indexes.pop(key, None)
            return None, []
        vectors = np.asarray([r.embedding for r in rows], dtype="float32")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        vectors = vectors / norms
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)
        self._indexes[key] = (index, rows)
        return index, rows

    def create_collection(self, session, *, workspace_id: str, kb_id: str, dim: int) -> dict:
        return {
            "name": f"kb_{kb_id}",
            "dim": dim,
            "count": self.info(session, workspace_id=workspace_id, kb_id=kb_id)["count"],
        }

    def upsert(self, session, records: list[VectorRecord]) -> int:
        from rag_studio.models import DocumentChunk

        for rec in records:
            row = session.get(DocumentChunk, rec.chunk_db_id)
            if row is not None:
                row.embedding = rec.embedding
        session.flush()
        if records:
            self._build(session, records[0].workspace_id, records[0].kb_id)
        return len(records)

    def delete_by_document(
        self, session, *, workspace_id: str, kb_id: str, document_id: str
    ) -> int:
        count = LocalExactAdapter().delete_by_document(
            session, workspace_id=workspace_id, kb_id=kb_id, document_id=document_id
        )
        self._build(session, workspace_id, kb_id)
        return count

    def delete_by_ids(
        self, session, *, workspace_id: str, kb_id: str, chunk_db_ids: list[str]
    ) -> int:
        count = LocalExactAdapter().delete_by_ids(
            session, workspace_id=workspace_id, kb_id=kb_id, chunk_db_ids=chunk_db_ids
        )
        self._build(session, workspace_id, kb_id)
        return count

    def search(
        self,
        session,
        query_vector: list[float],
        *,
        workspace_id: str,
        kb_id: str,
        k: int = 10,
        filters: dict | None = None,
        threshold: float | None = None,
    ) -> list[VectorHit]:
        import numpy as np

        index, rows = self._build(session, workspace_id, kb_id)
        if index is None:
            return []
        q = np.asarray([query_vector], dtype="float32")
        n = np.linalg.norm(q, axis=1, keepdims=True)
        q = q / (n if n[0][0] else 1.0)
        scores, idxs = index.search(q, min(k * 3, len(rows)))
        hits = []
        for score, idx in zip(scores[0], idxs[0], strict=True):
            if idx < 0:
                continue
            row = rows[int(idx)]
            meta = {**(row.chunk_metadata or {}), "document_id": row.document_id}
            if not _matches(meta, filters):
                continue
            if threshold is not None and float(score) < threshold:
                continue
            hits.append(
                VectorHit(
                    chunk_db_id=row.id,
                    chunk_id=row.chunk_id,
                    score=float(score),
                    rank=len(hits) + 1,
                    metadata=meta,
                )
            )
            if len(hits) >= k:
                break
        return hits

    def info(self, session, *, workspace_id: str, kb_id: str) -> dict:
        from rag_studio.models import DocumentChunk

        count = session.scalar(
            select(DocumentChunk.id)
            .where(
                DocumentChunk.workspace_id == workspace_id,
                DocumentChunk.kb_id == kb_id,
                DocumentChunk.embedding.is_not(None),
            )
            .limit(1)
        )
        total = len(
            session.scalars(
                select(DocumentChunk.id).where(
                    DocumentChunk.workspace_id == workspace_id,
                    DocumentChunk.kb_id == kb_id,
                    DocumentChunk.embedding.is_not(None),
                )
            ).all()
        )
        return {
            "name": f"kb_{kb_id}",
            "count": total,
            "dim": 0,
            "adapter": self.name,
            "available": count is not None or total == 0,
        }


class QdrantAdapter:
    """Qdrant over its REST API (no SDK dependency)."""

    name = "qdrant"

    def __init__(self, base_url: str, *, api_key: str = "", timeout_s: float = 30.0):
        self.base_url = (base_url or "http://localhost:6333").rstrip("/")
        self.api_key = api_key
        self.timeout_s = timeout_s

    def capabilities(self) -> dict:
        return {
            "search": True,
            "metadata_filter": True,
            "batch_upsert": True,
            "delete_by_document": True,
            "update": True,
            "approximate": True,
            "requires_install": "",
        }

    def _headers(self) -> dict:
        return {"api-key": self.api_key} if self.api_key else {}

    @staticmethod
    def _collection(kb_id: str) -> str:
        return "kb_" + re.sub(r"[^a-zA-Z0-9_]", "", kb_id)

    def _request(self, method: str, path: str, **kwargs):
        try:
            with httpx.Client(timeout=self.timeout_s) as client:
                resp = client.request(
                    method, f"{self.base_url}{path}", headers=self._headers(), **kwargs
                )
                resp.raise_for_status()
            return resp.json() if resp.content else {}
        except Exception as exc:
            raise VectorStoreError(f"qdrant request failed: {exc}") from exc

    def create_collection(self, session, *, workspace_id: str, kb_id: str, dim: int) -> dict:
        name = self._collection(kb_id)
        self._request(
            "PUT", f"/collections/{name}", json={"vectors": {"size": dim, "distance": "Cosine"}}
        )
        return {
            "name": name,
            "dim": dim,
            "count": self.info(session, workspace_id=workspace_id, kb_id=kb_id)["count"],
        }

    def upsert(self, session, records: list[VectorRecord]) -> int:
        if not records:
            return 0
        from rag_studio.models import DocumentChunk

        for rec in records:
            row = session.get(DocumentChunk, rec.chunk_db_id)
            if row is not None:
                row.embedding = rec.embedding
        session.flush()
        name = self._collection(records[0].kb_id)
        points = [
            {
                "id": abs(hash(rec.chunk_db_id)) % (2**63),
                "vector": rec.embedding,
                "payload": {
                    "chunk_db_id": rec.chunk_db_id,
                    "chunk_id": rec.chunk_id,
                    "workspace_id": rec.workspace_id,
                    "kb_id": rec.kb_id,
                    "document_id": rec.document_id,
                    **rec.metadata,
                },
            }
            for rec in records
        ]
        self._request(
            "PUT", f"/collections/{name}/points", params={"wait": "true"}, json={"points": points}
        )
        return len(records)

    def _filter(self, workspace_id: str, kb_id: str, document_id: str | None = None) -> dict:
        must = [
            {"key": "workspace_id", "match": {"value": workspace_id}},
            {"key": "kb_id", "match": {"value": kb_id}},
        ]
        if document_id:
            must.append({"key": "document_id", "match": {"value": document_id}})
        return {"must": must}

    def delete_by_document(
        self, session, *, workspace_id: str, kb_id: str, document_id: str
    ) -> int:
        self._request(
            "POST",
            f"/collections/{self._collection(kb_id)}/points/delete",
            params={"wait": "true"},
            json={"filter": self._filter(workspace_id, kb_id, document_id)},
        )
        return LocalExactAdapter().delete_by_document(
            session, workspace_id=workspace_id, kb_id=kb_id, document_id=document_id
        )

    def delete_by_ids(
        self, session, *, workspace_id: str, kb_id: str, chunk_db_ids: list[str]
    ) -> int:
        points = [abs(hash(cid)) % (2**63) for cid in chunk_db_ids]
        self._request(
            "POST",
            f"/collections/{self._collection(kb_id)}/points/delete",
            params={"wait": "true"},
            json={"points": points},
        )
        return LocalExactAdapter().delete_by_ids(
            session, workspace_id=workspace_id, kb_id=kb_id, chunk_db_ids=chunk_db_ids
        )

    def search(
        self,
        session,
        query_vector: list[float],
        *,
        workspace_id: str,
        kb_id: str,
        k: int = 10,
        filters: dict | None = None,
        threshold: float | None = None,
    ) -> list[VectorHit]:
        body: dict = {
            "vector": query_vector,
            "limit": k,
            "with_payload": True,
            "filter": self._filter(workspace_id, kb_id),
        }
        if threshold is not None:
            body["score_threshold"] = threshold
        result = self._request(
            "POST", f"/collections/{self._collection(kb_id)}/points/search", json=body
        )
        hits = []
        for _i, item in enumerate(result.get("result", []), start=1):
            payload = item.get("payload") or {}
            if filters and not _matches(payload, filters):
                continue
            hits.append(
                VectorHit(
                    chunk_db_id=payload.get("chunk_db_id", ""),
                    chunk_id=payload.get("chunk_id", ""),
                    score=float(item.get("score", 0.0)),
                    rank=len(hits) + 1,
                    metadata=payload,
                )
            )
        return hits

    def info(self, session, *, workspace_id: str, kb_id: str) -> dict:
        try:
            result = self._request("GET", f"/collections/{self._collection(kb_id)}")
            info = result.get("result", {})
            return {
                "name": self._collection(kb_id),
                "count": int(info.get("points_count", 0) or 0),
                "dim": 0,
                "adapter": self.name,
                "available": True,
            }
        except VectorStoreError:
            return {
                "name": self._collection(kb_id),
                "count": 0,
                "dim": 0,
                "adapter": self.name,
                "available": False,
            }


class UnsupportedAdapter:
    """Explicitly unsupported backend (chroma) — honest, with guidance."""

    def __init__(self, name: str, reason: str):
        self.name = name
        self.reason = reason

    def capabilities(self) -> dict:
        return {
            "search": False,
            "metadata_filter": False,
            "batch_upsert": False,
            "delete_by_document": False,
            "update": False,
            "approximate": False,
            "requires_install": self.reason,
        }

    def _raise(self, *args, **kwargs):
        raise UnsupportedVectorStore(f"{self.name} adapter is not enabled: {self.reason}")

    create_collection = _raise
    upsert = _raise
    delete_by_document = _raise
    delete_by_ids = _raise
    search = _raise
    info = _raise


def get_adapter(name: str, *, qdrant_base_url: str | None = None, qdrant_api_key: str = ""):
    normalized = (name or "local_exact").strip().lower()
    if normalized in {"local_exact", "local", "exact", "sqlite"}:
        return LocalExactAdapter()
    if normalized == "pgvector":
        return PgVectorAdapter()
    if normalized == "faiss":
        return FaissAdapter()
    if normalized == "qdrant":
        return QdrantAdapter(qdrant_base_url or "http://localhost:6333", api_key=qdrant_api_key)
    if normalized == "chroma":
        return UnsupportedAdapter(
            "chroma",
            "run a Chroma server and install the chroma client, then enable the adapter; meanwhile use local_exact or pgvector",
        )
    raise UnsupportedVectorStore(f"unknown vector store: {name}")


def registry() -> list[dict]:
    out = []
    for name in ("local_exact", "pgvector", "faiss", "qdrant", "chroma"):
        try:
            adapter = get_adapter(name)
            caps = adapter.capabilities()
            available = True
            note = ""
        except UnsupportedVectorStore as exc:
            caps = {"search": False}
            available = False
            note = str(exc)
        out.append({"name": name, "available": available, "capabilities": caps, "note": note})
    return out
