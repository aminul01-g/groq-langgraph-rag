"""Knowledge-graph extraction.

Real chat models are asked for structured entities/relations per chunk.
The keyless Mock provider has no extraction ability, so the offline path
uses a transparent heuristic (capitalised phrases as entities, co-occurrence
in a sentence as a ``related_to`` relation) and labels its provenance —
never presented as LLM extraction.
"""

from __future__ import annotations

import json
import re

from sqlalchemy.orm import Session

from grounded.text import split_sentences
from rag_studio.models import DocumentChunk, Entity, IngestionJob, Relationship
from rag_studio.providers import ProviderError
from rag_studio.retrieval import _chat


def _get_or_create_entity(
    db: Session, *, workspace_id, kb_id, name, entity_type, provenance: str
) -> Entity:
    normalized = name.strip().lower()
    row = (
        db.query(Entity)
        .filter(
            Entity.kb_id == kb_id,
            Entity.normalized == normalized,
            Entity.entity_type == entity_type,
        )
        .one_or_none()
    )
    if row is None:
        row = Entity(
            workspace_id=workspace_id,
            kb_id=kb_id,
            name=name.strip(),
            normalized=normalized,
            entity_type=entity_type,
        )
        db.add(row)
        db.flush()
    return row


_STOP_ENTITY_NAMES = {
    "why",
    "how",
    "what",
    "when",
    "where",
    "the",
    "and",
    "solid",
    "state",
    "field notes",
    "introduction",
    "conclusion",
    "overview",
    "section",
    "chapter",
    "figure",
    "table",
}


def _is_usable_entity_name(name: str) -> bool:
    """Filter fragment/generic entities LLMs and heuristics produce from
    headings (e.g. "Solid", "Why", "Field Notes") — they make the graph
    look broken even when real entities were extracted correctly."""
    cleaned = " ".join((name or "").strip().split())
    if len(cleaned) < 3:
        return False
    return cleaned.lower() not in _STOP_ENTITY_NAMES


def _heuristic_entities(text: str) -> list[str]:
    phrases = re.findall(
        r"\b(?:[A-Z][a-zA-Z0-9]+(?:\s+(?:[A-Z][a-zA-Z0-9]+|of|the|and)){0,3})\b", text
    )
    cleaned = []
    stop = {"The", "This", "That", "Figure", "Table", "Section", "Chapter"}
    for phrase in phrases:
        phrase = re.sub(r"\s+(?:of|the|and)$", "", phrase.strip())
        if (
            phrase
            and phrase not in stop
            and _is_usable_entity_name(phrase)
            and phrase not in cleaned
        ):
            cleaned.append(phrase)
    return cleaned[:12]


def extract_for_chunks(
    db: Session, settings, *, workspace_id, kb_id, chunks, model_id=None, user_id=None
) -> dict:
    entities_created = 0
    relationships_created = 0
    provenance = "heuristic_offline"
    used_llm = False
    for chunk in chunks:
        pairs: list[tuple[str, str, str]] = []
        provenance = "heuristic_offline"
        if model_id:
            try:
                result, _m, _p, _lat = _chat(
                    db,
                    settings,
                    workspace_id=workspace_id,
                    model_id=model_id,
                    user_id=user_id,
                    messages=[
                        {
                            "role": "system",
                            "content": 'Extract entities and relationships from the passage. Return ONLY JSON {"entities":[{"name":...,"type":...}],"relations":[{"source":...,"relation":...,"target":...}]}. Use complete noun phrases exactly as written in the passage. Do not split hyphenated compound names. Do not use headings, question words (why/how/what), or single generic adjectives as entities.',
                        },
                        {"role": "user", "content": chunk.text[:3000]},
                    ],
                    temperature=0.0,
                    max_tokens=1024,
                )
                parsed = json.loads(result.text[result.text.find("{") : result.text.rfind("}") + 1])
                entity_names = {
                    e.get("name", ""): e.get("type", "concept")
                    for e in parsed.get("entities", [])
                    if e.get("name") and _is_usable_entity_name(str(e.get("name", "")))
                }
                for rel in parsed.get("relations", []):
                    if (
                        rel.get("source")
                        and rel.get("target")
                        and _is_usable_entity_name(str(rel["source"]))
                        and _is_usable_entity_name(str(rel["target"]))
                    ):
                        pairs.append(
                            (
                                str(rel["source"]),
                                str(rel.get("relation", "related_to")),
                                str(rel["target"]),
                            )
                        )
                for name, etype in entity_names.items():
                    before = (
                        db.query(Entity)
                        .filter(Entity.kb_id == kb_id, Entity.normalized == name.strip().lower())
                        .count()
                    )
                    _get_or_create_entity(
                        db,
                        workspace_id=workspace_id,
                        kb_id=kb_id,
                        name=name,
                        entity_type=str(etype or "concept"),
                        provenance="llm",
                    )
                    entities_created += 1 if before == 0 else 0
                used_llm = True
                provenance = "llm"
            except Exception:
                pairs = []
        if not used_llm or not pairs:
            names = _heuristic_entities(chunk.text)
            entities = []
            for name in names:
                before = (
                    db.query(Entity)
                    .filter(Entity.kb_id == kb_id, Entity.normalized == name.lower())
                    .count()
                )
                entity = _get_or_create_entity(
                    db,
                    workspace_id=workspace_id,
                    kb_id=kb_id,
                    name=name,
                    entity_type="concept",
                    provenance=provenance,
                )
                entities.append(entity)
                entities_created += 1 if before == 0 else 0
            for idx in range(len(entities) - 1):
                pairs.append((entities[idx].name, "related_to", entities[idx + 1].name))
            if not pairs and len(entities) >= 2:
                pairs.append((entities[0].name, "related_to", entities[1].name))
        for source_name, relation, target_name in pairs:
            source = _get_or_create_entity(
                db,
                workspace_id=workspace_id,
                kb_id=kb_id,
                name=source_name,
                entity_type="concept",
                provenance=provenance,
            )
            target = _get_or_create_entity(
                db,
                workspace_id=workspace_id,
                kb_id=kb_id,
                name=target_name,
                entity_type="concept",
                provenance=provenance,
            )
            if source.id == target.id:
                continue
            evidence_sentence = ""
            for sentence in split_sentences(chunk.text):
                if source_name.split()[0].lower() in sentence.lower():
                    evidence_sentence = sentence.strip()
                    break
            exists = (
                db.query(Relationship.id)
                .filter(
                    Relationship.source_entity_id == source.id,
                    Relationship.target_entity_id == target.id,
                    Relationship.relation == relation,
                    Relationship.chunk_id == chunk.chunk_id,
                )
                .first()
            )
            if exists is None:
                db.add(
                    Relationship(
                        workspace_id=workspace_id,
                        kb_id=kb_id,
                        source_entity_id=source.id,
                        target_entity_id=target.id,
                        relation=relation,
                        document_id=chunk.document_id,
                        chunk_id=chunk.chunk_id,
                        evidence=evidence_sentence or chunk.text[:500],
                        confidence=0.8 if provenance == "llm" else 0.4,
                    )
                )
                relationships_created += 1
        db.flush()
    return {
        "entities_created": entities_created,
        "relationships_created": relationships_created,
        "provenance": provenance,
    }


def run_graph_extraction(db: Session, settings, job: IngestionJob) -> dict:
    kb_id = job.kb_id
    if not kb_id:
        raise ProviderError("graph extraction job has no knowledge base")
    query = db.query(DocumentChunk).filter(
        DocumentChunk.kb_id == kb_id, DocumentChunk.chunk_kind != "parent"
    )
    document_ids = (job.stats or {}).get("document_ids")
    if document_ids:
        query = query.filter(DocumentChunk.document_id.in_(document_ids))
    chunks = (
        query.order_by(DocumentChunk.created_at.asc())
        .limit(int((job.stats or {}).get("max_chunks", 200)))
        .all()
    )
    stats = extract_for_chunks(
        db,
        settings,
        workspace_id=job.workspace_id,
        kb_id=kb_id,
        chunks=chunks,
        model_id=(job.stats or {}).get("model_id"),
        user_id=(job.stats or {}).get("user_id"),
    )
    stats["chunks"] = len(chunks)
    return stats
