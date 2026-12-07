"""Advanced RAG engine: modular retrieval components + grounded generation.

The frozen ``grounded`` package supplies BM25, RRF fusion and citation
validation; this module adds provider-backed dense search over any vector
adapter, query rewriting/multi-query, reranking, parent-child expansion,
context compression/assembly, and fallbacks — recording a persisted
``ExecutionTrace`` for every run.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from grounded.bm25 import BM25Index
from grounded.generation import SYSTEM_PROMPT, parse_cited_sentences, validate_citations
from grounded.index import FusionConfig, reciprocal_rank_fusion
from grounded.text import tokenize
from grounded.types import Chunk as GroundedChunk
from grounded.types import Hit as GroundedHit
from rag_studio.models import Document, DocumentChunk, ExecutionTrace, KnowledgeBase
from rag_studio.providers import ProviderError
from rag_studio.resolvers import embed_texts, record_usage, resolve_adapter, resolve_model
from rag_studio.vectorstore import get_adapter


@dataclass
class InternalHit:
    row: DocumentChunk
    score: float
    rank: int
    source: str = "dense"
    rerank_score: float | None = None


@dataclass
class RagOutcome:
    answer: str
    abstained: bool
    hits: list[InternalHit] = field(default_factory=list)
    citations: list[dict] = field(default_factory=list)
    rewritten_query: str | None = None
    strategy: str = ""
    context: str = ""
    model_name: str = ""
    provider_id: str | None = None
    model_id: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    timings_ms: dict = field(default_factory=dict)
    stages: list[dict] = field(default_factory=list)
    trace: ExecutionTrace | None = None
    grounded: bool = True
    abstain_reason: str | None = None
    confidence: float = 0.0  # heuristic retrieval-confidence estimate in [0, 1]


DEFAULT_CONFIG: dict = {
    "strategy": "hybrid",
    "top_k": 5,
    "candidates": 100,
    "similarity_threshold": None,
    "rewrite_query": False,
    "multi_query": 1,
    "rerank": False,
    "rerank_model_id": None,
    "compress_context": False,
    "parent_child": False,
    "grounded_mode": "strict",
    "doc_ids": None,
    "metadata_filters": None,
    "max_context_chars": 12000,
    "containment_threshold": 0.55,
    "temperature": None,
    "max_tokens": None,
}

PIPELINE_TEMPLATES: dict[str, dict] = {
    "grounded_hybrid": {
        "name": "Grounded hybrid (default)",
        "description": "BM25 + dense fused with RRF, strict citation validation, abstains on weak evidence.",
        "config": {
            "components": [
                {"type": "hybrid_search", "params": {"candidates": 100}},
                {"type": "context_builder", "params": {}},
                {"type": "llm_generator", "params": {"grounded_mode": "strict"}},
                {"type": "citation_generator", "params": {}},
            ],
            "top_k": 5,
            "strategy": "hybrid",
            "grounded_mode": "strict",
        },
    },
    "dense_only": {
        "name": "Dense only",
        "description": "Vector search only — the right baseline when chunks are long-form prose.",
        "config": {
            "components": [
                {"type": "vector_search", "params": {}},
                {"type": "context_builder", "params": {}},
                {"type": "llm_generator", "params": {"grounded_mode": "strict"}},
                {"type": "citation_generator", "params": {}},
            ],
            "top_k": 5,
            "strategy": "dense",
            "grounded_mode": "strict",
        },
    },
    "bm25_only": {
        "name": "BM25 only",
        "description": "Lexical retrieval only — strong for codes, names and exact terms.",
        "config": {
            "components": [
                {"type": "bm25_search", "params": {}},
                {"type": "context_builder", "params": {}},
                {"type": "llm_generator", "params": {"grounded_mode": "strict"}},
                {"type": "citation_generator", "params": {}},
            ],
            "top_k": 5,
            "strategy": "bm25",
            "grounded_mode": "strict",
        },
    },
    "hybrid_rerank": {
        "name": "Hybrid + rerank",
        "description": "Hybrid retrieval, then LLM reranking of the candidate set.",
        "config": {
            "components": [
                {"type": "hybrid_search", "params": {"candidates": 100}},
                {"type": "reranker", "params": {"mode": "llm"}},
                {"type": "context_builder", "params": {}},
                {"type": "llm_generator", "params": {"grounded_mode": "strict"}},
                {"type": "citation_generator", "params": {}},
            ],
            "top_k": 5,
            "strategy": "hybrid",
            "rerank": True,
            "grounded_mode": "strict",
        },
    },
    "multi_query_hybrid": {
        "name": "Multi-query hybrid",
        "description": "Generate query variants, retrieve for each, fuse with RRF.",
        "config": {
            "components": [
                {"type": "multi_query", "params": {"count": 3}},
                {"type": "hybrid_search", "params": {"candidates": 80}},
                {"type": "context_builder", "params": {}},
                {"type": "llm_generator", "params": {"grounded_mode": "strict"}},
                {"type": "citation_generator", "params": {}},
            ],
            "top_k": 5,
            "strategy": "hybrid",
            "multi_query": 3,
            "grounded_mode": "strict",
        },
    },
    "assisted_general": {
        "name": "Assisted (KB + general fallback)",
        "description": "Answers from evidence when possible; falls back to general model knowledge, clearly flagged in the trace.",
        "config": {
            "components": [
                {"type": "hybrid_search", "params": {}},
                {"type": "context_builder", "params": {}},
                {"type": "llm_generator", "params": {"grounded_mode": "general"}},
                {"type": "citation_generator", "params": {}},
            ],
            "top_k": 5,
            "strategy": "hybrid",
            "grounded_mode": "general",
        },
    },
}

COMPONENT_TYPES = {
    "query_rewriter",
    "multi_query",
    "vector_search",
    "bm25_search",
    "hybrid_search",
    "metadata_filter",
    "reranker",
    "context_compressor",
    "context_builder",
    "llm_generator",
    "citation_generator",
    "parent_child_expander",
}


def validate_pipeline_config(config: dict) -> list[str]:
    errors = []
    if not isinstance(config, dict):
        return ["pipeline config must be an object"]
    components = config.get("components")
    if components is None:
        return errors  # flat RagConfig-style pipelines are accepted
    if not isinstance(components, list) or not components:
        return ["components must be a non-empty list"]
    for idx, comp in enumerate(components):
        ctype = comp.get("type") if isinstance(comp, dict) else None
        if ctype not in COMPONENT_TYPES:
            errors.append(f"component {idx}: unknown type {ctype!r}")
    return errors


def config_from_pipeline(config: dict) -> dict:
    merged = dict(DEFAULT_CONFIG)
    if not config:
        return merged
    merged.update({k: v for k, v in config.items() if k in DEFAULT_CONFIG and v is not None})
    types = {c.get("type") for c in config.get("components", []) if isinstance(c, dict)}
    if "reranker" in types:
        merged["rerank"] = True
    if "query_rewriter" in types:
        merged["rewrite_query"] = True
    if "multi_query" in types:
        for comp in config.get("components", []):
            if comp.get("type") == "multi_query":
                merged["multi_query"] = int((comp.get("params") or {}).get("count", 3))
    if "vector_search" in types and "bm25_search" not in types and "hybrid_search" not in types:
        merged["strategy"] = "dense"
    if "bm25_search" in types and "vector_search" not in types and "hybrid_search" not in types:
        merged["strategy"] = "bm25"
    if "context_compressor" in types:
        merged["compress_context"] = True
    if "parent_child_expander" in types:
        merged["parent_child"] = True
    for comp in config.get("components", []):
        if comp.get("type") == "llm_generator":
            mode = (comp.get("params") or {}).get("grounded_mode")
            if mode:
                merged["grounded_mode"] = mode
    return merged


def _filters_match(row: DocumentChunk, filters: dict | None, doc_ids: list[str] | None) -> bool:
    if doc_ids and row.document_id not in doc_ids:
        return False
    if not filters:
        return True
    meta = {
        **(row.chunk_metadata or {}),
        "document_id": row.document_id,
        "page": row.page,
        "section": row.section,
    }
    for key, expected in filters.items():
        actual = meta.get(key)
        if isinstance(expected, list) and actual not in expected:
            return False
        if not isinstance(expected, list) and actual != expected:
            return False
    return True


def _load_rows(
    db: Session, *, workspace_id: str, kb_id: str, doc_ids: list[str] | None, filters: dict | None
) -> list[DocumentChunk]:
    rows = (
        db.query(DocumentChunk)
        .filter(
            DocumentChunk.workspace_id == workspace_id,
            DocumentChunk.kb_id == kb_id,
            DocumentChunk.chunk_kind != "parent",
        )
        .all()
    )
    return [r for r in rows if _filters_match(r, filters, doc_ids)]


def _grounded_chunk(row: DocumentChunk) -> GroundedChunk:
    return GroundedChunk(
        chunk_id=row.chunk_id,
        doc_id=row.document_id,
        text=row.text,
        title=row.title,
        start=row.start_offset,
        end=row.end_offset,
    )


def _dense_hits(
    db, settings, *, workspace_id, kb, query, k, filters, doc_ids, threshold
) -> list[InternalHit]:
    rows = _load_rows(db, workspace_id=workspace_id, kb_id=kb.id, doc_ids=doc_ids, filters=filters)
    if not rows:
        return []
    vectors, _model = embed_texts(db, settings, workspace_id=workspace_id, kb=kb, texts=[query])
    adapter = get_adapter(
        kb.vector_store, qdrant_base_url=(kb.retrieval_config or {}).get("qdrant_base_url")
    )
    filters_payload: dict = {}
    if doc_ids:
        filters_payload["document_id"] = doc_ids
    if filters:
        filters_payload.update({kk: vv for kk, vv in filters.items() if kk != "document_id"})
    found = adapter.search(
        db,
        vectors[0],
        workspace_id=workspace_id,
        kb_id=kb.id,
        k=max(k, len(rows) if filters_payload else k),
        filters=filters_payload or None,
        threshold=threshold,
    )
    by_db_id = {r.id: r for r in rows}
    hits = []
    for item in found:
        row = by_db_id.get(item.chunk_db_id)
        if row is None:
            continue
        hits.append(InternalHit(row=row, score=item.score, rank=item.rank, source="dense"))
        if len(hits) >= k:
            break
    return hits


def _bm25_hits(rows: list[DocumentChunk], query: str, k: int) -> list[InternalHit]:
    if not rows:
        return []
    index = BM25Index([_grounded_chunk(r) for r in rows])
    by_chunk_id: dict[str, list[DocumentChunk]] = {}
    for row in rows:
        by_chunk_id.setdefault(row.chunk_id, []).append(row)
    hits = []
    used: set[str] = set()
    for _rank, ghit in enumerate(index.search(query, k=max(k * 3, k)), start=1):
        candidates = [r for r in by_chunk_id.get(ghit.chunk.chunk_id, []) if r.id not in used]
        if not candidates:
            continue
        row = candidates[0]
        used.add(row.id)
        hits.append(InternalHit(row=row, score=ghit.score, rank=len(hits) + 1, source="bm25"))
        if len(hits) >= k:
            break
    return hits


def _hybrid_hits(
    db, settings, *, workspace_id, kb, query, k, candidates, filters, doc_ids, threshold
) -> list[InternalHit]:
    rows = _load_rows(db, workspace_id=workspace_id, kb_id=kb.id, doc_ids=doc_ids, filters=filters)
    if not rows:
        return []
    dense = _dense_hits(
        db,
        settings,
        workspace_id=workspace_id,
        kb=kb,
        query=query,
        k=candidates,
        filters=filters,
        doc_ids=doc_ids,
        threshold=threshold,
    )
    lexical = _bm25_hits(rows, query, candidates)
    {r.id: r for r in rows}

    def to_grounded(hits: list[InternalHit]) -> list[GroundedHit]:
        return [
            GroundedHit(chunk=_grounded_chunk(h.row), score=h.score, rank=h.rank, source=h.source)
            for h in hits
        ]

    fused = reciprocal_rank_fusion(
        [to_grounded(dense), to_grounded(lexical)], k=max(k * 5, k), config=FusionConfig()
    )
    # Map fused chunk ids back to rows deterministically (first unused row).
    out: list[InternalHit] = []
    used_ids: set[str] = set()
    by_chunk_id: dict[str, list[DocumentChunk]] = {}
    for row in rows:
        by_chunk_id.setdefault(row.chunk_id, []).append(row)
    for ghit in fused:
        for row in by_chunk_id.get(ghit.chunk.chunk_id, []):
            if row.id not in used_ids:
                used_ids.add(row.id)
                out.append(
                    InternalHit(row=row, score=ghit.score, rank=len(out) + 1, source="hybrid")
                )
                break
        if len(out) >= k:
            break
    return out


def _retrieve_for_kb(db, settings, *, workspace_id, kb, query, cfg) -> list[InternalHit]:
    k = int(cfg["top_k"])
    candidates = int(cfg.get("candidates") or 100)
    threshold = cfg.get("similarity_threshold")
    strategy = str(cfg.get("strategy") or "hybrid").lower()
    if strategy == "dense":
        return _dense_hits(
            db,
            settings,
            workspace_id=workspace_id,
            kb=kb,
            query=query,
            k=k,
            filters=cfg.get("metadata_filters"),
            doc_ids=cfg.get("doc_ids"),
            threshold=threshold,
        )
    if strategy == "bm25":
        rows = _load_rows(
            db,
            workspace_id=workspace_id,
            kb_id=kb.id,
            doc_ids=cfg.get("doc_ids"),
            filters=cfg.get("metadata_filters"),
        )
        return _bm25_hits(rows, query, k)
    return _hybrid_hits(
        db,
        settings,
        workspace_id=workspace_id,
        kb=kb,
        query=query,
        k=k,
        candidates=candidates,
        filters=cfg.get("metadata_filters"),
        doc_ids=cfg.get("doc_ids"),
        threshold=threshold,
    )


def _chat(
    db,
    settings,
    *,
    workspace_id,
    model_id,
    messages,
    temperature=None,
    max_tokens=None,
    user_id=None,
):
    model = resolve_model(db, workspace_id=workspace_id, role="chat", model_id=model_id)
    if model is None:
        raise ProviderError(
            "no chat model configured: add a provider and select a chat model (seeded Mock works keyless)"
        )
    provider, adapter = resolve_adapter(db, settings, model)
    params = dict(model.params or {})
    if temperature is not None:
        params["temperature"] = temperature
    elif "temperature" not in params:
        params["temperature"] = 0.0
    if max_tokens is not None:
        params["max_tokens"] = max_tokens
    started = time.perf_counter()
    try:
        result = adapter.chat(messages, model.model_id, **params)
    except Exception:
        fallback_id = params.get("fallback_model_id") or (provider.config or {}).get(
            "fallback_model_id"
        )
        fallback = db.get(type(model), fallback_id) if fallback_id else None
        if fallback is None:
            fallback = (
                db.query(type(model))
                .filter(
                    type(model).workspace_id == workspace_id,
                    type(model).role == "chat",
                    type(model).enabled.is_(True),
                    type(model).id != model.id,
                )
                .order_by(type(model).is_default.desc())
                .first()
            )
        if fallback is None:
            raise
        _fb_provider, fb_adapter = resolve_adapter(db, settings, fallback)
        result = fb_adapter.chat(messages, fallback.model_id, **params)
        model = fallback
        provider = _fb_provider
    latency_ms = (time.perf_counter() - started) * 1000.0
    record_usage(
        db,
        workspace_id=workspace_id,
        provider_id=provider.id,
        model=model,
        operation="chat",
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        estimated_cost_usd=result.cost_usd,
        latency_ms=latency_ms,
        estimated=result.cost_usd == 0.0,
        user_id=user_id,
    )
    return result, model, provider, latency_ms


def _rewrite(db, settings, *, workspace_id, model_id, query, count, user_id):
    if count <= 1:
        result, _m, _p, _lat = _chat(
            db,
            settings,
            workspace_id=workspace_id,
            model_id=model_id,
            user_id=user_id,
            messages=[
                {
                    "role": "system",
                    "content": "Rewrite the search query to a clearer standalone form. Return ONLY the rewritten query.",
                },
                {"role": "user", "content": query},
            ],
            temperature=0.0,
            max_tokens=256,
        )
        rewritten = result.text.strip().splitlines()[0] if result.text.strip() else query
        return [rewritten] if rewritten else [query]
    result, _m, _p, _lat = _chat(
        db,
        settings,
        workspace_id=workspace_id,
        model_id=model_id,
        user_id=user_id,
        messages=[
            {
                "role": "system",
                "content": "Generate diverse search-query variants for the question. Return ONLY a JSON array of strings.",
            },
            {"role": "user", "content": f"Question: {query}\nVariants needed: {count}"},
        ],
        temperature=0.3,
        max_tokens=512,
    )
    try:
        parsed = json.loads(result.text[result.text.find("[") : result.text.rfind("]") + 1])
        variants = [str(v).strip() for v in parsed if str(v).strip()]
    except Exception:
        variants = []
    out = [query]
    for variant in variants:
        if variant not in out:
            out.append(variant)
    return out[:count]


def _rerank(
    db, settings, *, workspace_id, cfg, query, hits, model_id, user_id=None
) -> tuple[list[InternalHit], dict]:
    note: dict = {"mode": "none"}
    if not hits:
        return hits, note
    # Cross-encoder path (capability-gated on sentence_transformers actually being importable).
    try:
        from sentence_transformers import CrossEncoder  # type: ignore

        cross_name = cfg.get("cross_encoder_model", "cross-encoder/ms-marco-MiniLM-L-6-v2")
        encoder = CrossEncoder(cross_name)
        scores = encoder.predict([(query, h.row.text) for h in hits])
        for hit, score in zip(hits, scores, strict=True):
            hit.rerank_score = float(score)
        hits.sort(key=lambda h: h.rerank_score or 0.0, reverse=True)
        for rank, hit in enumerate(hits, start=1):
            hit.rank = rank
        note = {"mode": "cross_encoder", "model": cross_name}
        return hits, note
    except Exception:
        pass
    # LLM reranking fallback.
    try:
        listing = "\n".join(
            f"[{i}] (chunk {h.row.chunk_id}) {h.row.text[:300]}" for i, h in enumerate(hits)
        )
        result, model, _provider, _lat = _chat(
            db,
            settings,
            workspace_id=workspace_id,
            model_id=model_id,
            user_id=user_id,
            messages=[
                {
                    "role": "system",
                    "content": "Rank passages by relevance to the query. Return ONLY a JSON array of passage indexes, most relevant first.",
                },
                {"role": "user", "content": f"Query: {query}\n\nPassages:\n{listing}"},
            ],
            temperature=0.0,
            max_tokens=256,
        )
        order_text = result.text[result.text.find("[") : result.text.rfind("]") + 1]
        order = json.loads(order_text)
        reordered: list[InternalHit] = []
        seen: set[int] = set()
        for idx in order:
            if isinstance(idx, int) and 0 <= idx < len(hits) and idx not in seen:
                seen.add(idx)
                reordered.append(hits[idx])
        for hit in hits:
            if hits.index(hit) not in seen:
                reordered.append(hit)
        for rank, hit in enumerate(reordered, start=1):
            hit.rank = rank
            hit.rerank_score = round(1.0 - (rank - 1) / max(1, len(reordered)), 4)
        note = {"mode": "llm", "model": model.model_id}
        return reordered, note
    except Exception as exc:
        note = {"mode": "unavailable", "error": str(exc)[:300]}
        return hits, note


def _compress(text: str, query: str) -> str:
    q_words = set(tokenize(query))
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    scored = sorted(sentences, key=lambda s: len(set(tokenize(s)) & q_words), reverse=True)
    picked = [s for s in scored[:3] if set(tokenize(s)) & q_words] or sentences[:2]
    return " ".join(picked)


def _build_evidence(db, hits, cfg, query) -> tuple[str, list[InternalHit]]:
    filenames = {}
    doc_ids = {h.row.document_id for h in hits}
    if doc_ids:
        for doc in db.query(Document).filter(Document.id.in_(doc_ids)).all():
            filenames[doc.id] = doc.filename
    blocks: list[str] = []
    used = 0
    kept: list[InternalHit] = []
    max_chars = int(cfg.get("max_context_chars") or 12000)
    for hit in hits:
        text = (
            hit.row.parent_text
            if (cfg.get("parent_child") and hit.row.parent_text)
            else hit.row.text
        )
        if cfg.get("compress_context"):
            text = _compress(text, query)
        location = (
            f" | doc: {filenames.get(hit.row.document_id, hit.row.document_id)} | page: {hit.row.page} | section: {hit.row.section}"
            if (hit.row.page or hit.row.section)
            else f" | doc: {filenames.get(hit.row.document_id, hit.row.document_id)}"
        )
        block = f"Evidence [{hit.row.chunk_id}]{location}:\n{text}"
        if used and used + len(block) > max_chars:
            continue
        blocks.append(block)
        kept.append(hit)
        used += len(block)
    return "\n\n".join(blocks), kept


_CITATION_BRACKET_RE = re.compile(r"[【「]\s*([0-9a-fA-F]{8,32})\s*[】」]")


def _normalize_citation_brackets(text: str) -> str:
    """Normalise citation bracket variants some models emit (e.g. Groq's
    ``openai/gpt-oss-*`` uses ``【chunkid】``) to the ``[chunkid]`` form the
    grounded validator parses. Without this, a correct, well-cited answer
    scores "no citation" and the pipeline abstains."""
    return _CITATION_BRACKET_RE.sub(r"[\1]", text)


def _generate_grounded(
    db, settings, *, workspace_id, model_id, query, evidence_text, hits, cfg, user_id
):
    chunks_by_id = {h.row.chunk_id: h.row for h in hits}
    grounded_mode = str(cfg.get("grounded_mode") or "strict")
    threshold = float(cfg.get("containment_threshold") or 0.55)
    started = time.perf_counter()
    result, model, provider, _latency = _chat(
        db,
        settings,
        workspace_id=workspace_id,
        model_id=model_id,
        user_id=user_id,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Evidence:\n{evidence_text}\n\nQuestion: {query}"},
        ],
        temperature=cfg.get("temperature"),
        max_tokens=cfg.get("max_tokens"),
    )
    elapsed = (time.perf_counter() - started) * 1000.0
    raw_text = _normalize_citation_brackets(result.text or "")
    if "INSUFFICIENT_EVIDENCE" in raw_text and grounded_mode != "general":
        return {
            "text": "",
            "abstained": True,
            "reason": "generator reported insufficient evidence",
            "citations": [],
            "model": model,
            "provider": provider,
            "result": result,
            "latency_ms": elapsed,
            "grounded": True,
        }
    if grounded_mode == "general" and (not hits or "INSUFFICIENT_EVIDENCE" in raw_text):
        general, gmodel, gprovider, glat = _chat(
            db,
            settings,
            workspace_id=workspace_id,
            model_id=model_id,
            user_id=user_id,
            messages=[
                {
                    "role": "user",
                    "content": f"Answer the question using your general knowledge. Note any uncertainty.\n\nQuestion: {query}",
                }
            ],
            temperature=cfg.get("temperature"),
            max_tokens=cfg.get("max_tokens"),
        )
        return {
            "text": general.text.strip(),
            "abstained": False,
            "reason": None,
            "citations": [],
            "model": gmodel,
            "provider": gprovider,
            "result": general,
            "latency_ms": glat,
            "grounded": False,
        }
    parsed = parse_cited_sentences(raw_text)
    # validate_citations expects grounded Chunk objects keyed by chunk_id.
    grounded_chunks = {
        cid: GroundedChunk(
            chunk_id=cid,
            doc_id=row.document_id,
            text=row.parent_text if (cfg.get("parent_child") and row.parent_text) else row.text,
            title=row.title,
            start=row.start_offset,
            end=row.end_offset,
        )
        for cid, row in chunks_by_id.items()
    }
    validated = validate_citations(parsed, grounded_chunks, threshold=threshold)
    citations = [
        {
            "sentence": v.sentence,
            "chunk_id": v.chunk_ids[0] if v.chunk_ids else None,
            "chunk_ids": v.chunk_ids,
            "supported": v.supported,
            "containment": round(v.containment, 4),
            "reason": v.reason,
        }
        for v in validated
    ]
    supported = [v for v in validated if v.supported]
    if not supported:
        if grounded_mode == "general":
            return {
                "text": raw_text.strip(),
                "abstained": False,
                "reason": None,
                "citations": citations,
                "model": model,
                "provider": provider,
                "result": result,
                "latency_ms": elapsed,
                "grounded": False,
            }
        return {
            "text": "",
            "abstained": True,
            "reason": "no generated sentence passed citation validation",
            "citations": citations,
            "model": model,
            "provider": provider,
            "result": result,
            "latency_ms": elapsed,
            "grounded": True,
        }
    final_text = " ".join(f"{v.sentence} [{v.chunk_ids[0]}]" for v in supported)
    return {
        "text": final_text,
        "abstained": False,
        "reason": None,
        "citations": citations,
        "model": model,
        "provider": provider,
        "result": result,
        "latency_ms": elapsed,
        "grounded": True,
    }


def hit_to_dict(hit: InternalHit, filename: str = "") -> dict:
    row = hit.row
    return {
        "chunk_id": row.chunk_id,
        "chunk_db_id": row.id,
        "kb_id": row.kb_id,
        "document_id": row.document_id,
        "filename": filename,
        "page": row.page,
        "section": row.section,
        "title": row.title,
        "score": round(hit.score, 6),
        "rerank_score": (round(hit.rerank_score, 6) if hit.rerank_score is not None else None),
        "rank": hit.rank,
        "source": hit.source,
        "text": row.text[:1200],
        "start": row.start_offset,
        "end": row.end_offset,
    }


def _retrieval_confidence(
    hits: list[InternalHit], abstained: bool, citations: list[dict], top_k: int
) -> float:
    """Heuristic confidence estimate (not a calibrated probability).

    Combines how full the result set is, score spread relative to the top
    hit, and the share of emitted sentences that passed citation validation.
    Abstention scales it down sharply. Persisted on the trace for inspection.
    """
    if not hits:
        return 0.05
    filled = min(1.0, len(hits) / max(1, top_k))
    top_score = hits[0].score
    mean_score = sum(h.score for h in hits) / len(hits)
    ratio = (mean_score / top_score) if top_score > 0 else 0.5
    ratio = max(0.0, min(1.0, ratio))
    if citations:
        supported = sum(1 for c in citations if c.get("supported"))
        supported_fraction = supported / len(citations)
    else:
        supported_fraction = 0.5
    value = 0.15 + 0.35 * filled + 0.25 * ratio + 0.25 * supported_fraction
    if abstained:
        value *= 0.35
    return round(max(0.05, min(0.97, value)), 3)


def run_rag(
    db: Session,
    settings,
    *,
    workspace_id: str,
    kb_ids: list[str],
    query: str,
    config: dict | None = None,
    model_id: str | None = None,
    user_id: str | None = None,
    kind: str = "rag",
    conversation_id: str | None = None,
) -> RagOutcome:
    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update({k: v for k, v in config.items() if v is not None})
    timings: dict[str, float] = {}
    stages: list[dict] = []

    def stage(name: str, started: float, detail: dict | None = None):
        stages.append(
            {
                "stage": name,
                "ms": round((time.perf_counter() - started) * 1000.0, 2),
                "detail": detail or {},
            }
        )

    started_all = time.perf_counter()
    kbs: list[KnowledgeBase] = []
    for kb_id in kb_ids:
        kb = db.get(KnowledgeBase, kb_id)
        if kb is None or kb.workspace_id != workspace_id:
            raise ProviderError("knowledge base not found in this workspace")
        kbs.append(kb)

    # --- query transformation -------------------------------------------------
    rewritten: str | None = None
    queries = [query]
    if cfg.get("rewrite_query") or int(cfg.get("multi_query") or 1) > 1:
        t0 = time.perf_counter()
        try:
            queries = _rewrite(
                db,
                settings,
                workspace_id=workspace_id,
                model_id=model_id,
                query=query,
                count=int(cfg.get("multi_query") or 1),
                user_id=user_id,
            )
            rewritten = " | ".join(queries)
        except Exception as exc:
            stages.append(
                {
                    "stage": "query_rewrite",
                    "ms": 0.0,
                    "detail": {"error": str(exc)[:200], "fallback": "original query"},
                }
            )
            queries = [query]
        else:
            stage("query_rewrite", t0, {"queries": queries})

    # --- retrieval -------------------------------------------------------------
    t0 = time.perf_counter()
    all_hits: list[InternalHit] = []
    for kb in kbs:
        for variant in queries:
            hits_kb = _retrieve_for_kb(
                db, settings, workspace_id=workspace_id, kb=kb, query=variant, cfg=cfg
            )
            all_hits.extend(hits_kb)
    # Dedupe by chunk row, keep best score; RRF-like merge across variants/KBs.
    best: dict[str, InternalHit] = {}
    for hit in all_hits:
        existing = best.get(hit.row.id)
        if existing is None or hit.score > existing.score:
            best[hit.row.id] = hit
    hits = sorted(best.values(), key=lambda h: h.score, reverse=True)
    for rank, hit in enumerate(hits, start=1):
        hit.rank = rank
    stage("retrieve", t0, {"strategy": cfg.get("strategy"), "hits": len(hits), "queries": queries})

    if cfg.get("rerank"):
        t0 = time.perf_counter()
        hits, note = _rerank(
            db,
            settings,
            workspace_id=workspace_id,
            cfg=cfg,
            query=query,
            hits=hits,
            model_id=model_id,
            user_id=user_id,
        )
        stage("rerank", t0, note)

    hits = hits[: int(cfg.get("top_k") or 5)]
    t0 = time.perf_counter()
    evidence_text, kept_hits = _build_evidence(db, hits, cfg, query)
    stage(
        "context_assembly",
        t0,
        {
            "chars": len(evidence_text),
            "chunks": len(kept_hits),
            "compressed": bool(cfg.get("compress_context")),
        },
    )

    outcome_model_name = ""
    provider_id = None
    model_row_id = None
    prompt_tokens = completion_tokens = 0
    cost = 0.0
    citations: list[dict] = []
    answer_text = ""
    abstained = False
    abstain_reason: str | None = None
    grounded = True

    if not kept_hits:
        abstained = True
        abstain_reason = "no evidence retrieved"
        if str(cfg.get("grounded_mode")) == "general":
            t0 = time.perf_counter()
            gen = _generate_grounded(
                db,
                settings,
                workspace_id=workspace_id,
                model_id=model_id,
                query=query,
                evidence_text="",
                hits=[],
                cfg=cfg,
                user_id=user_id,
            )
            answer_text = gen["text"]
            abstained = gen["abstained"]
            abstain_reason = gen["reason"]
            grounded = gen["grounded"]
            citations = gen["citations"]
            outcome_model_name = gen["model"].model_id
            provider_id = gen["provider"].id
            model_row_id = gen["model"].id
            prompt_tokens = gen["result"].prompt_tokens
            completion_tokens = gen["result"].completion_tokens
            cost = gen["result"].cost_usd
            stage("generate", t0, {"grounded": grounded})
    else:
        t0 = time.perf_counter()
        gen = _generate_grounded(
            db,
            settings,
            workspace_id=workspace_id,
            model_id=model_id,
            query=query,
            evidence_text=evidence_text,
            hits=kept_hits,
            cfg=cfg,
            user_id=user_id,
        )
        answer_text = gen["text"]
        abstained = gen["abstained"]
        abstain_reason = gen["reason"]
        grounded = gen["grounded"]
        citations = gen["citations"]
        outcome_model_name = gen["model"].model_id
        provider_id = gen["provider"].id
        model_row_id = gen["model"].id
        prompt_tokens = gen["result"].prompt_tokens
        completion_tokens = gen["result"].completion_tokens
        cost = gen["result"].cost_usd
        stage(
            "generate",
            t0,
            {
                "grounded": grounded,
                "abstained": abstained,
                "supported": sum(1 for c in citations if c.get("supported")),
            },
        )

    timings = {s["stage"]: s["ms"] for s in stages}
    timings["total_ms"] = round((time.perf_counter() - started_all) * 1000.0, 2)

    filenames = {}
    if kept_hits:
        for doc in (
            db.query(Document).filter(Document.id.in_({h.row.document_id for h in kept_hits})).all()
        ):
            filenames[doc.id] = doc.filename
    hit_dicts = [hit_to_dict(h, filenames.get(h.row.document_id, "")) for h in kept_hits]
    confidence = _retrieval_confidence(kept_hits, abstained, citations, int(cfg.get("top_k") or 5))
    stages.append({"stage": "confidence", "ms": 0.0, "detail": {"confidence": confidence}})
    trace_params = {
        k: cfg.get(k)
        for k in (
            "strategy",
            "top_k",
            "candidates",
            "rewrite_query",
            "multi_query",
            "rerank",
            "compress_context",
            "parent_child",
            "grounded_mode",
            "similarity_threshold",
        )
    }
    trace_params["confidence"] = confidence
    trace_params["confidence_kind"] = "heuristic_estimate"

    trace = ExecutionTrace(
        workspace_id=workspace_id,
        kb_id=kb_ids[0] if kb_ids else None,
        conversation_id=conversation_id,
        kind=kind,
        query=query,
        rewritten_query=rewritten,
        strategy=f"{cfg.get('strategy')} top_k={cfg.get('top_k')} rerank={cfg.get('rerank')} mode={cfg.get('grounded_mode')}",
        provider_id=provider_id,
        model_id=model_row_id,
        model_name=outcome_model_name,
        params=trace_params,
        hits=hit_dicts,
        context=evidence_text[:20000],
        answer=answer_text,
        abstained=abstained,
        timings_ms=timings,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        estimated_cost_usd=cost,
        error=abstain_reason if abstained else None,
        stages=stages,
    )
    db.add(trace)
    db.flush()
    # Attach citation chunk details (filename/page) for the source panel.
    by_chunk = {h.row.chunk_id: h for h in kept_hits}
    for citation in citations:
        hit = by_chunk.get(citation.get("chunk_id") or "")
        if hit is not None:
            citation["document_id"] = hit.row.document_id
            citation["kb_id"] = hit.row.kb_id
            citation["chunk_db_id"] = hit.row.id
            citation["filename"] = filenames.get(hit.row.document_id, "")
            citation["page"] = hit.row.page
            citation["section"] = hit.row.section
    return RagOutcome(
        answer=answer_text,
        abstained=abstained,
        hits=kept_hits,
        citations=citations,
        rewritten_query=rewritten,
        strategy=trace.strategy,
        context=evidence_text,
        model_name=outcome_model_name,
        provider_id=provider_id,
        model_id=model_row_id,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        estimated_cost_usd=cost,
        timings_ms=timings,
        stages=stages,
        trace=trace,
        grounded=grounded,
        abstain_reason=abstain_reason,
        confidence=confidence,
    )


def stream_run_rag(
    db: Session,
    settings,
    *,
    workspace_id: str,
    kb_ids: list[str],
    query: str,
    config: dict | None = None,
    model_id: str | None = None,
    user_id: str | None = None,
    conversation_id: str | None = None,
):
    """SSE-friendly variant: yields retrieval hits first, then provider token
    deltas, then the validated final answer. The persisted trace/message are
    written from the validated result before the final event is emitted."""
    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update({k: v for k, v in config.items() if v is not None})
    kbs: list[KnowledgeBase] = []
    for kb_id in kb_ids:
        kb = db.get(KnowledgeBase, kb_id)
        if kb is None or kb.workspace_id != workspace_id:
            raise ProviderError("knowledge base not found in this workspace")
        kbs.append(kb)
    queries = [query]
    rewritten = None
    if cfg.get("rewrite_query") or int(cfg.get("multi_query") or 1) > 1:
        try:
            queries = _rewrite(
                db,
                settings,
                workspace_id=workspace_id,
                model_id=model_id,
                query=query,
                count=int(cfg.get("multi_query") or 1),
                user_id=user_id,
            )
            rewritten = " | ".join(queries)
        except Exception:
            queries = [query]
    all_hits: list[InternalHit] = []
    for kb in kbs:
        for variant in queries:
            all_hits.extend(
                _retrieve_for_kb(
                    db, settings, workspace_id=workspace_id, kb=kb, query=variant, cfg=cfg
                )
            )
    best: dict[str, InternalHit] = {}
    for hit in all_hits:
        if hit.row.id not in best or hit.score > best[hit.row.id].score:
            best[hit.row.id] = hit
    hits = sorted(best.values(), key=lambda h: h.score, reverse=True)
    if cfg.get("rerank"):
        hits, _note = _rerank(
            db,
            settings,
            workspace_id=workspace_id,
            cfg=cfg,
            query=query,
            hits=hits,
            model_id=model_id,
            user_id=user_id,
        )
    hits = hits[: int(cfg.get("top_k") or 5)]
    evidence_text, kept_hits = _build_evidence(db, hits, cfg, query)
    filenames = {}
    if kept_hits:
        for doc in (
            db.query(Document).filter(Document.id.in_({h.row.document_id for h in kept_hits})).all()
        ):
            filenames[doc.id] = doc.filename
    hit_dicts = [hit_to_dict(h, filenames.get(h.row.document_id, "")) for h in kept_hits]
    yield {"type": "hits", "hits": hit_dicts, "rewritten_query": rewritten}

    grounded_mode = str(cfg.get("grounded_mode") or "strict")
    if not kept_hits and grounded_mode != "general":
        yield {
            "type": "final",
            "answer": "",
            "abstained": True,
            "reason": "no evidence retrieved",
            "citations": [],
            "hits": hit_dicts,
            "grounded": True,
        }
        return

    model = resolve_model(db, workspace_id=workspace_id, role="chat", model_id=model_id)
    if model is None:
        raise ProviderError("no chat model configured")
    provider, adapter = resolve_adapter(db, settings, model)
    params = dict(model.params or {})
    if cfg.get("temperature") is not None:
        params["temperature"] = cfg["temperature"]
    elif "temperature" not in params:
        params["temperature"] = 0.0
    if cfg.get("max_tokens"):
        params["max_tokens"] = cfg["max_tokens"]
    if kept_hits:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Evidence:\n{evidence_text}\n\nQuestion: {query}"},
        ]
    else:
        messages = [
            {
                "role": "user",
                "content": f"Answer using general knowledge; note uncertainty.\n\nQuestion: {query}",
            }
        ]
    raw_parts: list[str] = []
    started = time.perf_counter()
    try:
        for delta in adapter.stream_chat(messages, model.model_id, **params):
            if delta:
                raw_parts.append(delta)
                yield {"type": "token", "text": delta}
        raw_text = _normalize_citation_brackets("".join(raw_parts))
    except Exception as exc:
        gen = _generate_grounded(
            db,
            settings,
            workspace_id=workspace_id,
            model_id=model_id,
            query=query,
            evidence_text=evidence_text,
            hits=kept_hits,
            cfg=cfg,
            user_id=user_id,
        )
        yield {"type": "fallback", "error": str(exc)[:300]}
        yield {
            "type": "final",
            "answer": gen["text"],
            "abstained": gen["abstained"],
            "reason": gen["reason"],
            "citations": gen["citations"],
            "hits": hit_dicts,
            "grounded": gen["grounded"],
            "model": gen["model"].model_id,
        }
        return
    latency_ms = (time.perf_counter() - started) * 1000.0
    record_usage(
        db,
        workspace_id=workspace_id,
        provider_id=provider.id,
        model=model,
        operation="chat",
        prompt_tokens=len(evidence_text) // 4,
        completion_tokens=len(raw_text) // 4,
        latency_ms=latency_ms,
        estimated=True,
        user_id=user_id,
    )
    # Validate exactly as the non-streaming path does.
    threshold = float(cfg.get("containment_threshold") or 0.55)
    if "INSUFFICIENT_EVIDENCE" in raw_text and grounded_mode != "general":
        yield {
            "type": "final",
            "answer": "",
            "abstained": True,
            "reason": "generator reported insufficient evidence",
            "citations": [],
            "hits": hit_dicts,
            "grounded": True,
            "model": model.model_id,
        }
        return
    if not kept_hits:
        yield {
            "type": "final",
            "answer": raw_text.strip(),
            "abstained": False,
            "reason": None,
            "citations": [],
            "hits": hit_dicts,
            "grounded": False,
            "model": model.model_id,
        }
        return
    grounded_chunks = {
        h.row.chunk_id: GroundedChunk(
            chunk_id=h.row.chunk_id,
            doc_id=h.row.document_id,
            text=h.row.parent_text
            if (cfg.get("parent_child") and h.row.parent_text)
            else h.row.text,
            title=h.row.title,
            start=h.row.start_offset,
            end=h.row.end_offset,
        )
        for h in kept_hits
    }
    validated = validate_citations(
        parse_cited_sentences(raw_text), grounded_chunks, threshold=threshold
    )
    citations = [
        {
            "sentence": v.sentence,
            "chunk_id": v.chunk_ids[0] if v.chunk_ids else None,
            "chunk_ids": v.chunk_ids,
            "supported": v.supported,
            "containment": round(v.containment, 4),
            "reason": v.reason,
        }
        for v in validated
    ]
    supported = [v for v in validated if v.supported]
    by_chunk = {h.row.chunk_id: h for h in kept_hits}
    for citation in citations:
        hit = by_chunk.get(citation.get("chunk_id") or "")
        if hit is not None:
            citation.update(
                {
                    "document_id": hit.row.document_id,
                    "kb_id": hit.row.kb_id,
                    "chunk_db_id": hit.row.id,
                    "filename": filenames.get(hit.row.document_id, ""),
                    "page": hit.row.page,
                    "section": hit.row.section,
                }
            )
    if not supported and grounded_mode != "general":
        yield {
            "type": "final",
            "answer": "",
            "abstained": True,
            "reason": "no generated sentence passed citation validation",
            "citations": citations,
            "hits": hit_dicts,
            "grounded": True,
            "model": model.model_id,
        }
        return
    final_text = (
        " ".join(f"{v.sentence} [{v.chunk_ids[0]}]" for v in supported)
        if supported
        else raw_text.strip()
    )
    yield {
        "type": "final",
        "answer": final_text,
        "abstained": False,
        "reason": None,
        "citations": citations,
        "hits": hit_dicts,
        "grounded": bool(supported),
        "model": model.model_id,
    }
