"""Evidence-map tests: claim extraction, provenance, agreement and conflict."""

from fastapi.testclient import TestClient

from grounded.chunking import chunk_document
from grounded.embeddings import HashingEmbedder
from grounded.evidence import (
    RELATION_CONTRADICTS,
    RELATION_SUPPORTS,
    build_evidence_map,
    claims_from_chunk,
    sentence_spans,
)
from grounded.generation import TemplateGenerator
from grounded.pipeline import GroundedPipeline, build_searcher
from grounded.serving import create_app
from grounded.types import Hit

SUPPORT_A = "Soil moisture sensors should be calibrated every month to stay accurate."
SUPPORT_B = "Soil moisture sensors should be calibrated every month for reliable readings."
NEGATED = "Soil moisture sensors should not be calibrated every month according to the vendor."
NUMBER_A = "Rice yield increased by 20 percent with drip irrigation in the trial."
NUMBER_B = "Rice yield increased by 35 percent with drip irrigation in the trial."
UNRELATED = "The finance ministry announced a new bond auction schedule on Tuesday."

DOC = " ".join([SUPPORT_A, SUPPORT_B, NEGATED, NUMBER_A, NUMBER_B, UNRELATED])


def _hits(*chunks) -> list[Hit]:
    return [
        Hit(chunk=chunk, score=1.0 - index * 0.1, rank=index + 1)
        for index, chunk in enumerate(chunks)
    ]


def _map_for(doc: str = DOC):
    chunks = chunk_document("evidence-doc", doc)
    return build_evidence_map("soil moisture and rice yield", _hits(*chunks))


def test_sentence_spans_are_exact_offsets():
    text = "First sentence here. Second one follows! Third?"
    spans = sentence_spans(text)
    assert [text[start:end] for start, end in spans] == [
        "First sentence here.",
        "Second one follows!",
        "Third?",
    ]


def test_sentence_spans_respect_line_boundaries():
    text = (
        "# Heading\n\nA real claim about soil moisture sensors.\nAnother line without punctuation"
    )
    spans = sentence_spans(text)
    pieces = [text[start:end] for start, end in spans]
    assert "# Heading" in pieces
    assert "A real claim about soil moisture sensors." in pieces
    assert "Another line without punctuation" in pieces
    # No span may straddle a newline.
    assert all("\n" not in piece for piece in pieces)


def test_claims_preserve_verifiable_provenance():
    chunk = chunk_document("provenance", DOC)[0]
    claims = claims_from_chunk(chunk)
    assert claims
    for claim in claims:
        assert chunk.text[claim.start : claim.end] == claim.text
        assert claim.chunk_id == chunk.chunk_id
        assert claim.doc_id == chunk.doc_id


def test_short_sentences_are_not_claims():
    chunk = chunk_document("short", "Too short. Also short.")[0]
    assert claims_from_chunk(chunk) == []


def test_supporting_claims_are_linked():
    evidence_map = _map_for()
    supports = [link for link in evidence_map.links if link.relation == RELATION_SUPPORTS]
    assert supports, evidence_map.links


def test_negated_claim_contradicts_positive_claim():
    evidence_map = _map_for()
    contradictions = [link for link in evidence_map.links if link.relation == RELATION_CONTRADICTS]
    assert contradictions
    reasons = " ".join(reason for link in contradictions for reason in link.reasons)
    assert "polarity" in reasons or "conflicting numeric" in reasons


def test_conflicting_numbers_are_flagged_with_both_values():
    evidence_map = _map_for()
    numeric = [
        link
        for link in evidence_map.links
        if link.relation == RELATION_CONTRADICTS
        and any("numeric" in reason for reason in link.reasons)
    ]
    assert numeric
    joined = " ".join(reason for link in numeric for reason in link.reasons)
    assert "20.0" in joined and "35.0" in joined


def test_unrelated_claim_is_not_linked_to_everything():
    evidence_map = _map_for()
    unrelated_index = next(
        index for index, claim in enumerate(evidence_map.claims) if claim.text == UNRELATED
    )
    touching = [link for link in evidence_map.links if unrelated_index in (link.left, link.right)]
    assert touching == []


def test_clusters_group_related_claims_and_flag_conflict():
    evidence_map = _map_for()
    assert evidence_map.clusters
    assert any(cluster.has_conflict for cluster in evidence_map.clusters)
    assert all(cluster.claim_indices for cluster in evidence_map.clusters)


def test_stats_and_serialisation():
    evidence_map = _map_for()
    payload = evidence_map.to_dict()
    stats = payload["stats"]
    assert stats["claims"] == len(evidence_map.claims)
    assert stats["contradictions"] == evidence_map.conflicts
    assert payload["query"] == "soil moisture and rice yield"
    assert payload["truncated"] is False


def test_empty_retrieval_returns_empty_map():
    evidence_map = build_evidence_map("nothing", [])
    assert evidence_map.claims == []
    assert evidence_map.clusters == []
    assert evidence_map.stats()["claims"] == 0


def test_claim_limit_marks_map_truncated():
    chunk = chunk_document("many", DOC * 2)[0]
    evidence_map = build_evidence_map("soil", _hits(chunk), max_claims=2)
    assert len(evidence_map.claims) == 2
    assert evidence_map.truncated is True


def test_map_is_deterministic():
    first = _map_for().to_dict()
    second = _map_for().to_dict()
    assert first == second


def test_serving_evidence_endpoint():
    chunks = chunk_document("arch", DOC)
    pipeline = GroundedPipeline(
        build_searcher(chunks, HashingEmbedder(dim=256)), TemplateGenerator()
    )
    client = TestClient(create_app(pipeline, chunk_count=len(chunks)))
    response = client.post(
        "/evidence", json={"question": "soil moisture sensors calibration", "top_k": 5}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["request_id"]
    assert body["stats"]["claims"] >= 1
    assert "clusters" in body and "links" in body
