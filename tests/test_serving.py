"""Serving tests: contracts, readiness, rate limiting, metrics, timeouts."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from grounded.chunking import chunk_document
from grounded.embeddings import HashingEmbedder
from grounded.generation import INSUFFICIENT, LLMResult, TemplateGenerator
from grounded.pipeline import GroundedPipeline, build_searcher
from grounded.serving import create_app

DOC = (
    "The Streamlit frontend runs on port 8501. "
    "It provides the chat interface.\n\n"
    "The FastAPI backend runs on port 8000. "
    "It exposes the chat endpoint."
)


def _client(*, generator=None, chunk_count=None, **kwargs):
    chunks = chunk_document("arch", DOC)
    pipeline = GroundedPipeline(
        build_searcher(chunks, HashingEmbedder(dim=256)), generator or TemplateGenerator()
    )
    app = create_app(
        pipeline, chunk_count=len(chunks) if chunk_count is None else chunk_count, **kwargs
    )
    return TestClient(app)


def test_cors_headers_present():
    client = _client()
    response = client.post(
        "/ask",
        json={"question": "which port?"},
        headers={"Origin": "https://example.pages.dev"},
    )
    assert response.headers.get("access-control-allow-origin") == "*"


def test_demo_page_served_at_root():
    client = _client()
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Grounded RAG" in response.text
    assert "/ask" in response.text
    assert "API_BASE" in response.text


def test_health_and_ready():
    client = _client()
    assert client.get("/healthz").json() == {"status": "ok"}
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json()["chunks"] > 0


def test_readyz_503_when_index_empty():
    client = _client(chunk_count=0)
    assert client.get("/readyz").status_code == 503
    response = client.post("/ask", json={"question": "which port?"})
    assert response.status_code == 503


def test_ask_returns_cited_answer_with_request_id():
    client = _client()
    response = client.post(
        "/ask",
        json={"question": "which port does the frontend run on"},
        headers={"X-Request-Id": "test-req-1"},
    )
    assert response.status_code == 200
    assert response.headers["X-Request-Id"] == "test-req-1"
    body = response.json()
    assert body["request_id"] == "test-req-1"
    assert body["route"] in {"retrieve", "abstain"}
    if not body["abstained"]:
        assert body["citations"]
        assert all(c["supported"] for c in body["citations"])


def test_ask_abstains_on_insufficient_evidence():
    class RefusingGenerator:
        name = "refusing-test"

        def generate(self, query, evidence):
            return LLMResult(text=INSUFFICIENT, model=self.name)

    client = _client(generator=RefusingGenerator())
    body = client.post("/ask", json={"question": "what is the airspeed of a swallow"}).json()
    assert body["abstained"] is True
    assert body["answer"] == ""


def test_rate_limit_returns_429():
    client = _client(rate_limit_per_minute=2)
    assert client.post("/ask", json={"question": "port?"}).status_code == 200
    assert client.post("/ask", json={"question": "port?"}).status_code == 200
    limited = client.post("/ask", json={"question": "port?"})
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "60"


def test_metrics_after_requests():
    client = _client()
    client.post("/ask", json={"question": "which port does the backend run on"})
    text = client.get("/metrics").text
    assert "grounded_ask_total" in text
    assert "grounded_ask_latency_seconds_count 1" in text


def test_timeout_returns_504():
    class SlowGenerator:
        name = "slow-test"

        def generate(self, query, evidence):
            time.sleep(0.6)
            return LLMResult(text="too late", model=self.name)

    client = _client(generator=SlowGenerator(), timeout_s=0.05)
    response = client.post("/ask", json={"question": "which port?"})
    assert response.status_code == 504
    assert response.json()["error"] == "timeout"


def test_invalid_question_rejected():
    client = _client()
    assert client.post("/ask", json={"question": ""}).status_code == 422
