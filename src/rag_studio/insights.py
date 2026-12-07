"""Knowledge intelligence over a knowledge base: deterministic, inspectable.

Everything here is computed from stored rows with the frozen ``grounded``
evidence machinery — no extra model calls except the research brief, which
reuses the bounded agent workflow. Each result carries chunk/document
provenance so a user can open the exact passages behind an insight.

Analyses:
- contradiction scan: claim-level evidence map over the whole KB; clusters
  whose claims link as *contradicts* (opposite polarity / conflicting numbers)
  are surfaced with both sides cited.
- topic discovery: greedy leader clustering over chunk embeddings when present
  (else lexical token vectors), labelled by TF-IDF head terms.
- knowledge gaps: abstained questions from traces, failed documents,
  thinly-sourced graph entities, single-document topics, never-retrieved chunks.
- temporal coverage: year distribution (metadata first, then in-text years)
  with explicit gaps in the covered span.
- research brief: agent "report" workflow + evidence map + sources for one
  research question across one or more KBs.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from sqlalchemy.orm import Session

from grounded.evidence import build_evidence_map
from grounded.text import tokenize
from grounded.types import Chunk as GroundedChunk
from grounded.types import Hit as GroundedHit
from rag_studio.agents import run_agent
from rag_studio.models import (
    Document,
    DocumentChunk,
    Entity,
    ExecutionTrace,
    Relationship,
)

MAX_CONTRADICTION_CHUNKS = 400
MAX_TOPICS_CHUNKS = 800
MAX_CLAIMS = 300
_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")

_STOPWORDS = frozenset(
    [
        "the",
        "a",
        "an",
        "and",
        "or",
        "of",
        "to",
        "in",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "for",
        "on",
        "with",
        "as",
        "by",
        "at",
        "from",
        "that",
        "this",
        "it",
        "its",
        "into",
        "than",
        "then",
        "such",
        "these",
        "those",
        "there",
        "here",
        "which",
        "who",
        "whom",
        "what",
        "when",
        "where",
        "will",
        "would",
        "can",
        "could",
        "should",
        "may",
        "might",
        "must",
        "shall",
        "do",
        "does",
        "did",
        "have",
        "has",
        "had",
        "not",
        "no",
        "yes",
        "if",
        "but",
        "also",
        "more",
        "most",
        "other",
        "some",
        "any",
        "each",
        "both",
        "between",
        "through",
        "during",
        "before",
        "after",
        "above",
        "below",
        "over",
        "under",
        "again",
        "further",
        "once",
        "all",
    ]
)


def _chunks(db: Session, workspace_id: str, kb_id: str, limit: int) -> list[DocumentChunk]:
    return (
        db.query(DocumentChunk)
        .filter(
            DocumentChunk.workspace_id == workspace_id,
            DocumentChunk.kb_id == kb_id,
            DocumentChunk.chunk_kind == "chunk",
        )
        .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index, DocumentChunk.id)
        .limit(limit)
        .all()
    )


def _filenames(db: Session, chunks: list[DocumentChunk]) -> dict[str, str]:
    doc_ids = {c.document_id for c in chunks}
    if not doc_ids:
        return {}
    rows = db.query(Document).filter(Document.id.in_(doc_ids)).all()
    return {d.id: d.filename for d in rows}


def _grounded_hit(row: DocumentChunk, rank: int) -> GroundedHit:
    return GroundedHit(
        chunk=GroundedChunk(
            chunk_id=row.chunk_id,
            doc_id=row.document_id,
            text=row.text,
            title=row.title,
            start=row.start_offset,
            end=row.end_offset,
        ),
        score=1.0,
        rank=rank,
        source="kb_scan",
    )


def _claim_is_substantive(text: str) -> bool:
    """Filter fragment claims (URL lines, headings, list debris) out of a KB-wide scan.

    The frozen evidence map was designed for retrieved passages answering a
    query; scanning a whole KB also yields line fragments whose embedded
    numbers (e.g. inside URLs) would otherwise read as contradictions.
    A substantive claim needs at least four alphabetic content tokens making
    up at least half of its tokens.
    """
    tokens = tokenize(text)
    alpha = [t for t in tokens if t.isalpha() and len(t) >= 3]
    return len(alpha) >= 4 and len(alpha) >= 0.5 * max(1, len(tokens))


def contradiction_scan(db: Session, workspace_id: str, kb_id: str) -> dict:
    """KB-wide deterministic claim map; conflicting clusters fully cited."""
    chunks = _chunks(db, workspace_id, kb_id, MAX_CONTRADICTION_CHUNKS)
    filenames = _filenames(db, chunks)
    by_chunk_id = {c.chunk_id: c for c in chunks}
    hits = [_grounded_hit(c, i) for i, c in enumerate(chunks)]
    evidence_map = build_evidence_map("Knowledge base claim map", hits, max_claims=MAX_CLAIMS)
    raw = evidence_map.to_dict()
    claims = raw["claims"]

    def cite(claim: dict) -> dict:
        row = by_chunk_id.get(claim["chunkId"])
        return {
            **claim,
            "filename": filenames.get(row.document_id, "") if row else "",
            "page": row.page if row else None,
        }

    contradictions = []
    conflicting_pairs: set[tuple[int, int]] = set()
    for link in raw["links"]:
        if link["relation"] != "contradicts":
            continue
        # KB-wide scans are noisier than query-scoped maps: only surface pairs
        # with substantial lexical overlap (the frozen map's floor is 0.20).
        if link["overlap"] < 0.35:
            continue
        left_claim = claims[link["left"]]
        right_claim = claims[link["right"]]
        if not (
            _claim_is_substantive(left_claim["text"]) and _claim_is_substantive(right_claim["text"])
        ):
            continue
        conflicting_pairs.add((link["left"], link["right"]))
        contradictions.append(
            {
                "left": cite(left_claim),
                "right": cite(right_claim),
                "overlap": link["overlap"],
                "reasons": link["reasons"],
            }
        )

    clusters = []
    conflicting_clusters = 0
    for cluster in raw["clusters"]:
        member_set = set(cluster["claims"])
        has_conflict = any(
            left in member_set and right in member_set for left, right in conflicting_pairs
        )
        if has_conflict:
            conflicting_clusters += 1
        entry = {
            "label": cluster["label"],
            "has_conflict": has_conflict,
            "stance_counts": cluster["stanceCounts"],
            "claim_count": len(cluster["claims"]),
        }
        if has_conflict:
            entry["claims"] = [
                cite(claims[i])
                for i in cluster["claims"]
                if _claim_is_substantive(claims[i]["text"])
            ]
        clusters.append(entry)
    stats = {
        **raw["stats"],
        "contradictions": len(contradictions),
        "conflictingClusters": conflicting_clusters,
        "fragment_claims_filtered": raw["stats"]["claims"]
        - sum(1 for c in claims if _claim_is_substantive(c["text"])),
    }

    return {
        "kb_id": kb_id,
        "chunks_scanned": len(chunks),
        "truncated": len(chunks) >= MAX_CONTRADICTION_CHUNKS or raw["truncated"],
        "stats": stats,
        "contradictions": contradictions,
        "clusters": clusters,
        "method": (
            "Deterministic claim extraction + pairwise comparison (frozen grounded "
            "evidence map): opposite polarity or conflicting numbers on claims with "
            "Jaccard overlap ≥ 0.35 mark a contradiction. Fragment claims (URL lines, headings) are "
            "filtered out before reporting. Lexical heuristic — review the cited "
            "passages; it is a triage signal, not proof."
        ),
    }


def _topic_terms(members: list[DocumentChunk], df: Counter[str], total: int) -> list[str]:
    tf: Counter[str] = Counter()
    for row in members:
        for tok in tokenize(row.text):
            if len(tok) >= 3 and tok not in _STOPWORDS and not tok.isdigit():
                tf[tok] += 1
    scored = sorted(
        tf.items(),
        key=lambda kv: (-(kv[1] * math.log((total + 1) / (df.get(kv[0], 0) + 1))), kv[0]),
    )
    return [term for term, _score in scored[:6]]


def _cosine_dense(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _cosine_sparse(a: Counter[str], b: Counter[str]) -> float:
    if len(a) > len(b):
        a, b = b, a
    dot = sum(v * b.get(k, 0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def discover_topics(db: Session, workspace_id: str, kb_id: str, max_topics: int = 8) -> dict:
    """Cluster chunks into topics (embedding cosine when available, else lexical)."""
    chunks = _chunks(db, workspace_id, kb_id, MAX_TOPICS_CHUNKS)
    filenames = _filenames(db, chunks)
    with_embeddings = [c for c in chunks if isinstance(c.embedding, list) and len(c.embedding) >= 8]
    use_dense = len(chunks) > 0 and len(with_embeddings) >= max(1, int(0.9 * len(chunks)))
    threshold = 0.55 if use_dense else 0.30

    vectors: list = []
    for row in chunks:
        if use_dense:
            vectors.append([float(v) for v in (row.embedding or [])])
        else:
            vectors.append(Counter(t for t in tokenize(row.text) if len(t) >= 3))

    clusters: list[list[int]] = []
    representatives: list[int] = []
    for idx, vec in enumerate(vectors):
        placed = False
        for ci, rep in enumerate(representatives):
            sim = (
                _cosine_dense(vec, vectors[rep]) if use_dense else _cosine_sparse(vec, vectors[rep])
            )
            if sim >= threshold:
                clusters[ci].append(idx)
                placed = True
                break
        if not placed:
            representatives.append(idx)
            clusters.append([idx])

    df: Counter[str] = Counter()
    for row in chunks:
        df.update({t for t in tokenize(row.text) if len(t) >= 3 and t not in _STOPWORDS})

    topics = []
    singletons = 0
    for members_idx in clusters:
        members = [chunks[i] for i in members_idx]
        if len(members) < 2:
            singletons += len(members)
            continue
        terms = _topic_terms(members, df, len(chunks))
        doc_ids = {m.document_id for m in members}
        topics.append(
            {
                "label": " · ".join(terms[:3]) if terms else "Untitled topic",
                "terms": terms,
                "chunk_count": len(members),
                "document_count": len(doc_ids),
                "documents": sorted({filenames.get(d, "") for d in doc_ids} - {""})[:10],
                "representative_chunks": [
                    {
                        "chunk_id": m.chunk_id,
                        "chunk_db_id": m.id,
                        "filename": filenames.get(m.document_id, ""),
                        "page": m.page,
                        "excerpt": m.text[:240],
                    }
                    for m in members[:3]
                ],
            }
        )
    topics.sort(key=lambda t: (-t["chunk_count"], t["label"]))

    return {
        "kb_id": kb_id,
        "method": (
            "Greedy leader clustering over stored chunk embeddings (cosine ≥ 0.55), "
            "labelled by TF-IDF head terms."
            if use_dense
            else "No complete embeddings in this KB — greedy leader clustering over "
            "lexical token vectors (cosine ≥ 0.30), labelled by TF-IDF head terms."
        ),
        "chunks_considered": len(chunks),
        "truncated": len(chunks) >= MAX_TOPICS_CHUNKS,
        "singleton_chunks": singletons,
        "topics": topics[:max_topics],
    }


def _chunk_years(row: DocumentChunk) -> set[int]:
    meta = row.chunk_metadata or {}
    years: set[int] = set()
    for key in ("year", "published_year", "publication_year"):
        value = meta.get(key)
        if isinstance(value, int) and 1800 <= value <= 2100:
            years.add(value)
        elif isinstance(value, str):
            match = _YEAR_RE.search(value)
            if match:
                years.add(int(match.group(0)))
    if years:
        return years
    for key in ("date", "published_at", "published_date", "created"):
        value = meta.get(key)
        if isinstance(value, str):
            match = _YEAR_RE.search(value)
            if match:
                years.add(int(match.group(0)))
    if years:
        return years
    return {int(m.group(0)) for m in _YEAR_RE.finditer(row.text[:8000])}


def temporal_coverage(db: Session, workspace_id: str, kb_id: str) -> dict:
    """Year distribution across the KB with explicit uncovered spans."""
    chunks = _chunks(db, workspace_id, kb_id, 5000)
    filenames = _filenames(db, chunks)
    by_year: dict[int, dict] = {}
    undated = 0
    for row in chunks:
        years = _chunk_years(row)
        if not years:
            undated += 1
            continue
        for year in years:
            bucket = by_year.setdefault(year, {"chunks": 0, "documents": set()})
            bucket["chunks"] += 1
            bucket["documents"].add(row.document_id)
    timeline = [
        {
            "year": year,
            "chunks": by_year[year]["chunks"],
            "documents": len(by_year[year]["documents"]),
        }
        for year in sorted(by_year)
    ]
    gaps: list[dict] = []
    if len(timeline) >= 2:
        span_start, span_end = timeline[0]["year"], timeline[-1]["year"]
        if span_end - span_start <= 200:
            missing = [y for y in range(span_start, span_end + 1) if y not in by_year]
            run_start: int | None = None
            prev: int | None = None
            for year in missing:
                if run_start is None:
                    run_start = prev = year
                elif year == (prev or 0) + 1:
                    prev = year
                else:
                    gaps.append({"from_year": run_start, "to_year": prev})
                    run_start = prev = year
            if run_start is not None:
                gaps.append({"from_year": run_start, "to_year": prev})
    return {
        "kb_id": kb_id,
        "method": (
            "Years taken from chunk metadata when present, else years mentioned in "
            "chunk text. A chunk mentioning several years counts once per year."
        ),
        "chunks_considered": len(chunks),
        "undated_chunks": undated,
        "span": (
            {"from_year": timeline[0]["year"], "to_year": timeline[-1]["year"]}
            if timeline
            else None
        ),
        "timeline": timeline,
        "coverage_gaps": gaps,
        "documents_indexed": len(filenames),
    }


def knowledge_gaps(db: Session, workspace_id: str, kb_id: str) -> dict:
    """Where the KB cannot currently answer: abstentions, failures, thin spots."""
    abstained = (
        db.query(ExecutionTrace)
        .filter(
            ExecutionTrace.workspace_id == workspace_id,
            ExecutionTrace.kb_id == kb_id,
            ExecutionTrace.abstained.is_(True),
        )
        .order_by(ExecutionTrace.created_at.desc())
        .limit(50)
        .all()
    )
    unanswered = [
        {
            "question": t.query,
            "trace_id": t.id,
            "kind": t.kind,
            "created_at": t.created_at.isoformat() if t.created_at else None,
        }
        for t in abstained
    ]

    failed_docs = (
        db.query(Document)
        .filter(
            Document.workspace_id == workspace_id,
            Document.kb_id == kb_id,
            Document.status == "failed",
        )
        .all()
    )

    # Thin entities: mentioned by at most one relationship / one document.
    entity_docs: dict[str, set[str]] = defaultdict(set)
    entity_links: Counter[str] = Counter()
    for rel in (
        db.query(Relationship)
        .filter(Relationship.workspace_id == workspace_id, Relationship.kb_id == kb_id)
        .all()
    ):
        for eid in (rel.source_entity_id, rel.target_entity_id):
            entity_links[eid] += 1
            if rel.document_id:
                entity_docs[eid].add(rel.document_id)
    thin_entities = []
    for entity in (
        db.query(Entity).filter(Entity.workspace_id == workspace_id, Entity.kb_id == kb_id).all()
    ):
        docs = entity_docs.get(entity.id, set())
        if entity_links.get(entity.id, 0) <= 1 or len(docs) <= 1:
            thin_entities.append(
                {
                    "name": entity.name,
                    "type": entity.entity_type,
                    "relationships": entity_links.get(entity.id, 0),
                    "documents": len(docs),
                }
            )
    thin_entities.sort(key=lambda e: (e["relationships"], e["name"]))

    topics = discover_topics(db, workspace_id, kb_id)
    single_source_topics = [
        {
            "label": t["label"],
            "chunk_count": t["chunk_count"],
            "document": (t["documents"] or [""])[0],
        }
        for t in topics["topics"]
        if t["document_count"] == 1
    ]

    retrieved_ids: set[str] = set()
    for trace in (
        db.query(ExecutionTrace)
        .filter(ExecutionTrace.workspace_id == workspace_id, ExecutionTrace.kb_id == kb_id)
        .order_by(ExecutionTrace.created_at.desc())
        .limit(1000)
        .all()
    ):
        for hit in trace.hits or []:
            if isinstance(hit, dict) and hit.get("chunk_id"):
                retrieved_ids.add(str(hit["chunk_id"]))

    all_chunks = _chunks(db, workspace_id, kb_id, 5000)
    filenames = _filenames(db, all_chunks)
    never = [c for c in all_chunks if c.chunk_id not in retrieved_ids]
    never_sample = [
        {
            "chunk_id": c.chunk_id,
            "chunk_db_id": c.id,
            "document_id": c.document_id,
            "filename": filenames.get(c.document_id, ""),
            "page": c.page,
            "excerpt": c.text[:180],
        }
        for c in never[:10]
    ]

    return {
        "kb_id": kb_id,
        "unanswered_questions": unanswered,
        "failed_documents": [
            {"filename": d.filename, "error": (d.error or "")[:300]} for d in failed_docs
        ],
        "thin_entities": thin_entities[:25],
        "single_source_topics": single_source_topics,
        "never_retrieved": {
            "count": len(never),
            "of_chunks": len(all_chunks),
            "traces_considered": 1000,
            "sample": never_sample,
        },
        "summary": {
            "unanswered_topics": len(unanswered),
            "failed_documents": len(failed_docs),
            "thin_entities": len(thin_entities),
            "single_source_topics": len(single_source_topics),
            "never_retrieved_chunks": len(never),
        },
    }


def research_brief(
    db: Session,
    settings,
    *,
    workspace_id: str,
    kb_ids: list[str],
    question: str,
    model_id: str | None = None,
    user_id: str | None = None,
) -> dict:
    """Citation-grounded research brief: agent report + evidence map + sources."""
    outcome = run_agent(
        db,
        settings,
        workspace_id=workspace_id,
        kb_ids=kb_ids,
        task_type="report",
        prompt=question,
        model_id=model_id,
        user_id=user_id,
    )
    chunk_db_ids = [
        h["chunk_db_id"]
        for h in outcome.get("hits", [])
        if isinstance(h, dict) and h.get("chunk_db_id")
    ]
    rows = (
        db.query(DocumentChunk).filter(DocumentChunk.id.in_(chunk_db_ids)).all()
        if chunk_db_ids
        else []
    )
    order = {cid: i for i, cid in enumerate(chunk_db_ids)}
    rows.sort(key=lambda r: order.get(r.id, 0))
    filenames = _filenames(db, rows)
    hits = [_grounded_hit(r, i) for i, r in enumerate(rows)]
    evidence_map = build_evidence_map(question, hits, max_claims=MAX_CLAIMS).to_dict()
    sources = sorted({filenames.get(r.document_id, "") for r in rows} - {""})
    answer = outcome.get("answer", "")
    return {
        "question": question,
        "brief": answer,
        "insufficient_evidence": not bool(rows) or "could not find sufficient evidence" in answer,
        "sources": sources,
        "passages": len(rows),
        "evidence_map": {
            "stats": evidence_map["stats"],
            "contradictions": [
                link for link in evidence_map["links"] if link["relation"] == "contradicts"
            ][:20],
            "claims": evidence_map["claims"][:60],
        },
        "trace_id": outcome.get("trace_id"),
        "model": outcome.get("model", ""),
        "method": (
            "Bounded agent workflow (plan → retrieve → synthesise) over the selected "
            "knowledge bases, plus a deterministic claim-level evidence map over the "
            "retrieved passages. Claims in [chunkid] citations resolve to passages."
        ),
    }
