"""End-to-end platform tests for RAG Studio (mock provider, no real keys)."""

from __future__ import annotations

import base64
import csv
import io
import time
import zipfile
from datetime import UTC

import pytest
from fastapi.testclient import TestClient

from rag_studio.config import Settings
from rag_studio.main import create_app


@pytest.fixture()
def platform(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'studio.db'}",
        data_dir=tmp_path / "data",
        jwt_secret="test-secret",
        encryption_key_b64=base64.b64encode(b"\x01" * 32).decode(),
        allow_private_urls=False,
        rate_limit_per_minute=10000,
    )
    app = create_app(settings)
    return TestClient(app), settings, app


def _register(client: TestClient, email="ada@example.com", name="Ada"):
    resp = client.post(
        "/api/v1/auth/register", json={"name": name, "email": email, "password": "correct-horse-9"}
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    client.headers.update({"Authorization": f"Bearer {data['access_token']}"})
    return data


def _workspace(client: TestClient):
    resp = client.post(
        "/api/v1/workspaces", json={"name": "Ada Workspace", "seed_mock_provider": True}
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _wait_job(client: TestClient, workspace_id: str, job_id: str, timeout_s: float = 20.0):
    deadline = time.time() + timeout_s
    last = None
    while time.time() < deadline:
        resp = client.get(f"/api/v1/workspaces/{workspace_id}/ingestion-jobs")
        assert resp.status_code == 200, resp.text
        for job in resp.json():
            if job["id"] == job_id:
                last = job
                if job["status"] in {"completed", "failed"}:
                    return job
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not finish: {last}")


def _make_kb_with_doc(client: TestClient, workspace_id: str, text: str, filename="notes.txt"):
    kb_resp = client.post(
        f"/api/v1/workspaces/{workspace_id}/knowledge-bases", json={"name": "Docs"}
    )
    assert kb_resp.status_code == 201, kb_resp.text
    kb = kb_resp.json()
    up = client.post(
        f"/api/v1/workspaces/{workspace_id}/knowledge-bases/{kb['id']}/documents",
        files={"file": (filename, io.BytesIO(text.encode()), "text/plain")},
    )
    assert up.status_code == 202, up.text
    payload = up.json()
    job = _wait_job(client, workspace_id, payload["job"]["id"])
    assert job["status"] == "completed", job
    return kb, payload["document"]


DOC_TEXT = (
    "# Soil Moisture\n\n"
    "The capital of France is Paris. Paris is known for the Eiffel Tower.\n\n"
    "Volcanic soil retains moisture well for root vegetables. "
    "Gardeners measure soil moisture with a simple probe."
)


def test_register_login_and_me(platform):
    client, _settings, _app = platform
    data = _register(client)
    assert data["user"]["email"] == "ada@example.com"
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200 and me.json()["name"] == "Ada"

    other = TestClient(_app)
    bad = other.post(
        "/api/v1/auth/login", json={"email": "ada@example.com", "password": "wrong-password"}
    )
    assert bad.status_code == 401
    good = other.post(
        "/api/v1/auth/login", json={"email": "ada@example.com", "password": "correct-horse-9"}
    )
    assert good.status_code == 200
    refreshed = other.post(
        "/api/v1/auth/refresh", cookies={"refresh_token": good.json()["refresh_token"]}
    )
    assert refreshed.status_code == 200
    # Multi-tab rotation grace: the just-rotated token still works briefly…
    grace = other.post(
        "/api/v1/auth/refresh", cookies={"refresh_token": good.json()["refresh_token"]}
    )
    assert grace.status_code == 200
    # …but not once the revocation is older than the grace window.
    from datetime import datetime, timedelta

    from rag_studio.models import Session as AuthSession
    from rag_studio.security import hash_token

    db = _app.state.session_factory()
    try:
        old_session = (
            db.query(AuthSession)
            .filter(AuthSession.refresh_token_hash == hash_token(good.json()["refresh_token"]))
            .one()
        )
        old_session.updated_at = datetime.now(UTC) - timedelta(minutes=10)
        db.commit()
    finally:
        db.close()
    stale = other.post(
        "/api/v1/auth/refresh", cookies={"refresh_token": good.json()["refresh_token"]}
    )
    assert stale.status_code == 401


def test_password_reset_flow(platform):
    client, _settings, _app = platform
    _register(client)
    resp = client.post("/api/v1/auth/password-reset/request", json={"email": "ada@example.com"})
    assert resp.status_code == 202
    token = resp.json()["dev_reset_token"]
    assert token
    confirm = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "new-password-9"},
    )
    assert confirm.status_code == 200
    login = TestClient(_app).post(
        "/api/v1/auth/login", json={"email": "ada@example.com", "password": "new-password-9"}
    )
    assert login.status_code == 200


def test_workspace_isolation(platform):
    client, _s, app = platform
    _register(client)
    ws = _workspace(client)
    assert ws["seeded_mock"] is not None

    stranger = TestClient(app)
    _register(stranger, email="mallory@example.com", name="Mallory")
    resp = stranger.get(f"/api/v1/workspaces/{ws['id']}")
    assert resp.status_code == 404  # existence never leaked across tenants


def test_provider_key_encrypted_and_masked(platform):
    client, _settings, _app = platform
    _register(client)
    ws = _workspace(client)
    resp = client.post(
        f"/api/v1/workspaces/{ws['id']}/providers",
        json={"name": "Groq", "type": "groq", "api_key": "gsk_super_secret_value"},
    )
    assert resp.status_code == 201, resp.text
    created = resp.json()
    assert created["api_key_set"] is True
    assert "gsk_super_secret_value" not in resp.text

    session_factory = _app.state.session_factory
    db = session_factory()
    try:
        from rag_studio.models import Provider

        row = db.get(Provider, created["id"])
        assert row.encrypted_api_key and "gsk_super_secret_value" not in row.encrypted_api_key
    finally:
        db.close()

    test = client.post(f"/api/v1/workspaces/{ws['id']}/providers/{created['id']}/test-connection")
    assert test.status_code == 200
    assert test.json()["capabilities"]["chat"] is True

    mock_test = client.get(f"/api/v1/workspaces/{ws['id']}/providers")
    mock_id = next(p["id"] for p in mock_test.json() if p["type"] == "mock")
    discovered = client.get(f"/api/v1/workspaces/{ws['id']}/providers/{mock_id}/discover-models")
    assert discovered.status_code == 200
    assert {m["id"] for m in discovered.json()} == {"mock-chat", "mock-embed"}


def test_ingestion_chunks_and_chat_with_citations(platform):
    client, _s, _app = platform
    _register(client)
    ws = _workspace(client)
    kb, doc = _make_kb_with_doc(client, ws["id"], DOC_TEXT)
    assert doc["status"] == "queued" or doc["status"] == "ready"

    chunks = client.get(
        f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/documents/{doc['id']}/chunks"
    )
    assert chunks.status_code == 200, chunks.text
    items = chunks.json()["items"]
    assert chunks.json()["total"] >= 1
    assert any("Paris" in c["text"] for c in items)

    ask = client.post(
        f"/api/v1/workspaces/{ws['id']}/rag/ask",
        json={"kb_id": kb["id"], "query": "What is the capital of France?"},
    )
    assert ask.status_code == 200, ask.text
    body = ask.json()
    assert body["abstained"] is False
    assert "Paris" in body["answer"]
    assert body["citations"] and body["citations"][0]["supported"] is True
    assert body["trace_id"]

    trace = client.get(f"/api/v1/workspaces/{ws['id']}/traces/{body['trace_id']}")
    assert trace.status_code == 200
    assert trace.json()["hits"]


def test_chat_conversation_and_streaming(platform):
    client, _s, _app = platform
    _register(client)
    ws = _workspace(client)
    kb, _doc = _make_kb_with_doc(client, ws["id"], DOC_TEXT)
    conv = client.post(
        f"/api/v1/workspaces/{ws['id']}/conversations", json={"kb_id": kb["id"], "title": "Q&A"}
    )
    assert conv.status_code == 201, conv.text
    conv_id = conv.json()["id"]

    sent = client.post(
        f"/api/v1/workspaces/{ws['id']}/conversations/{conv_id}/messages",
        json={"content": "What is the capital of France?"},
    )
    assert sent.status_code == 201, sent.text
    assert "Paris" in sent.json()["assistant_message"]["content"]

    streamed = client.post(
        f"/api/v1/workspaces/{ws['id']}/conversations/{conv_id}/messages/stream",
        json={"content": "How do gardeners measure soil moisture?"},
    )
    assert streamed.status_code == 200, streamed.text
    assert streamed.headers["content-type"].startswith("text/event-stream")
    assert '"type": "hits"' in streamed.text
    assert '"type": "final"' in streamed.text
    assert "moisture" in streamed.text.lower()

    fetched = client.get(f"/api/v1/workspaces/{ws['id']}/conversations/{conv_id}")
    roles = [m["role"] for m in fetched.json()["messages"]]
    assert roles == ["user", "assistant", "user", "assistant"]


def test_delete_document_removes_retrievability_and_duplicates(platform):
    client, _s, _app = platform
    _register(client)
    ws = _workspace(client)
    kb, doc = _make_kb_with_doc(client, ws["id"], DOC_TEXT)

    duplicate = client.post(
        f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/documents",
        files={"file": ("notes.txt", io.BytesIO(DOC_TEXT.encode()), "text/plain")},
    )
    assert duplicate.status_code == 409

    deleted = client.delete(
        f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/documents/{doc['id']}"
    )
    assert deleted.status_code == 200
    ask = client.post(
        f"/api/v1/workspaces/{ws['id']}/rag/ask",
        json={"kb_id": kb["id"], "query": "What is the capital of France?"},
    )
    assert ask.json()["abstained"] is True


def test_unanswerable_question_abstains(platform):
    client, _s, _app = platform
    _register(client)
    ws = _workspace(client)
    kb, _doc = _make_kb_with_doc(client, ws["id"], DOC_TEXT)
    ask = client.post(
        f"/api/v1/workspaces/{ws['id']}/rag/ask",
        json={"kb_id": kb["id"], "query": "What is the chemical symbol for unobtainium?"},
    )
    assert ask.status_code == 200
    # Either a strict abstention or zero supported citations — never a confident fabrication.
    body = ask.json()
    assert body["abstained"] is True or not any(c["supported"] for c in body["citations"])


def test_pipeline_execute_and_trace(platform):
    client, _s, _app = platform
    _register(client)
    ws = _workspace(client)
    kb, _doc = _make_kb_with_doc(client, ws["id"], DOC_TEXT)
    created = client.post(
        f"/api/v1/workspaces/{ws['id']}/rag-pipelines",
        json={"name": "Hybrid", "kb_id": kb["id"], "config": {"template": "grounded_hybrid"}},
    )
    assert created.status_code == 201, created.text
    pipeline_id = created.json()["id"]
    run = client.post(
        f"/api/v1/workspaces/{ws['id']}/rag-pipelines/{pipeline_id}/execute",
        json={"query": "What is the capital of France?"},
    )
    assert run.status_code == 200, run.text
    assert run.json()["abstained"] is False
    assert run.json()["trace_id"]
    traces = client.get(f"/api/v1/workspaces/{ws['id']}/traces?kind=pipeline")
    assert traces.json() and traces.json()[0]["kind"] == "pipeline"


def test_api_key_scopes(platform):
    client, _s, _app = platform
    _register(client)
    ws = _workspace(client)
    created = client.post(
        f"/api/v1/workspaces/{ws['id']}/api-keys", json={"name": "reader", "scopes": ["read"]}
    )
    assert created.status_code == 201, created.text
    plaintext = created.json()["api_key"]
    assert created.json()["api_key"].startswith("rsk_")

    key_client = TestClient(_app)
    key_client.headers.update({"X-API-Key": plaintext})
    assert key_client.get(f"/api/v1/workspaces/{ws['id']}/knowledge-bases").status_code == 200
    denied = key_client.post(
        f"/api/v1/workspaces/{ws['id']}/knowledge-bases", json={"name": "Nope"}
    )
    assert denied.status_code == 403


def test_evaluation_experiment_measured_metrics(platform):
    client, _s, _app = platform
    _register(client)
    ws = _workspace(client)
    kb, doc = _make_kb_with_doc(client, ws["id"], DOC_TEXT)
    chunks = client.get(
        f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/documents/{doc['id']}/chunks"
    ).json()["items"]
    paris_chunk = next(c for c in chunks if "Paris" in c["text"])

    dataset = client.post(
        f"/api/v1/workspaces/{ws['id']}/evaluation-datasets", json={"name": "Smoke set"}
    )
    ds_id = dataset.json()["id"]
    case = client.post(
        f"/api/v1/workspaces/{ws['id']}/evaluation-datasets/{ds_id}/cases",
        json={
            "question": "What is the capital of France?",
            "reference_answer": "Paris",
            "relevant_chunk_ids": [paris_chunk["chunk_id"]],
            "relevant_doc_ids": [doc["id"]],
        },
    )
    assert case.status_code == 201, case.text

    exp = client.post(
        f"/api/v1/workspaces/{ws['id']}/evaluation-experiments",
        json={"name": "baseline", "kb_id": kb["id"], "config": {"dataset_id": ds_id}},
    )
    assert exp.status_code == 202, exp.text
    exp_id = exp.json()["id"]

    deadline = time.time() + 30
    final = None
    while time.time() < deadline:
        resp = client.get(f"/api/v1/workspaces/{ws['id']}/evaluation-experiments/{exp_id}")
        final = resp.json()
        if final["status"] == "completed":
            break
        time.sleep(0.2)
    assert final is not None and final["status"] == "completed", final
    metrics = final["metrics"]
    assert metrics.get("metric_type", True)
    assert metrics["recall@5_chunks"] == 1.0
    assert metrics["cases"] == 1.0

    baseline = client.post(
        f"/api/v1/workspaces/{ws['id']}/evaluation-experiments/baseline/scifact/import"
    )
    assert baseline.status_code == 201, baseline.text
    assert baseline.json()["source"] == "frozen_benchmark"
    assert baseline.json()["metrics"]["dense_ndcg@10"] == pytest.approx(0.7215)


def test_agent_and_graph(platform):
    client, _s, _app = platform
    _register(client)
    ws = _workspace(client)
    kb, _doc = _make_kb_with_doc(client, ws["id"], DOC_TEXT)

    agent = client.post(
        f"/api/v1/workspaces/{ws['id']}/agents/run",
        json={
            "task_type": "summarize",
            "prompt": "Summarize what the documents say about soil moisture.",
            "kb_ids": [kb["id"]],
        },
    )
    assert agent.status_code == 200, agent.text
    assert agent.json()["trace_id"]
    assert agent.json()["steps"]

    # Internal agent sub-steps are not listed as top-level traces by default.
    traces = client.get(f"/api/v1/workspaces/{ws['id']}/traces").json()
    kinds = {t["kind"] for t in traces}
    assert "agent" in kinds
    assert "agent_step" not in kinds

    extract = client.post(
        f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/graph/extract", json={}
    )
    assert extract.status_code == 202, extract.text
    job_id = extract.json()["job_id"]
    job = _wait_job(client, ws["id"], job_id)
    assert job["status"] == "completed", job

    graph = client.get(f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/graph")
    assert graph.status_code == 200
    assert graph.json()["nodes"]  # heuristic entities from capitalised phrases


def test_multi_format_parsing(platform):
    client, _s, _app = platform
    _register(client)
    ws = _workspace(client)
    kb_resp = client.post(
        f"/api/v1/workspaces/{ws['id']}/knowledge-bases", json={"name": "Formats"}
    )
    kb = kb_resp.json()

    csv_buffer = io.StringIO()
    writer = csv.writer(csv_buffer)
    writer.writerow(["city", "country"])
    writer.writerow(["Paris", "France"])
    writer.writerow(["Berlin", "Germany"])
    formats = [
        ("data.csv", csv_buffer.getvalue().encode(), "text/csv", "Berlin"),
        ("data.json", b'{"city": "Paris", "country": "France"}', "application/json", "Paris"),
        (
            "page.html",
            b"<html><head><title>Capitals</title></head><body><h1>France</h1><p>The capital of France is Paris.</p></body></html>",
            "text/html",
            "Paris",
        ),
    ]
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("inside.txt", "Inside the archive, Paris is the capital of France.")
    formats.append(("bundle.zip", archive.getvalue(), "application/zip", "Paris"))

    for filename, payload, mime, needle in formats:
        up = client.post(
            f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/documents",
            files={"file": (filename, io.BytesIO(payload), mime)},
        )
        assert up.status_code == 202, (filename, up.text)
        job = _wait_job(client, ws["id"], up.json()["job"]["id"])
        assert job["status"] == "completed", (filename, job)
        doc_id = up.json()["document"]["id"]
        preview = client.get(
            f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/documents/{doc_id}/preview"
        )
        assert needle in preview.json()["text_preview"], filename


def test_url_ingestion_ssrf_guard(platform):
    client, _s, _app = platform
    _register(client)
    ws = _workspace(client)
    kb_resp = client.post(f"/api/v1/workspaces/{ws['id']}/knowledge-bases", json={"name": "Web"})
    kb = kb_resp.json()
    resp = client.post(
        f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/documents/url",
        json={"url": "http://127.0.0.1:8501/admin"},
    )
    assert resp.status_code == 400
    resp2 = client.post(
        f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/documents/url",
        json={"url": "file:///etc/passwd"},
    )
    assert resp2.status_code == 400


def test_normalize_citation_brackets():
    # Regression (found live with Groq gpt-oss): models may cite with
    # CJK brackets 【id】; the grounded validator only parses [id], so a
    # correct answer previously abstained with "no citation".
    from rag_studio.retrieval import _normalize_citation_brackets

    text = (
        "Solid-state batteries improve safety【23fe33eb73a3e70c】. Plain [23fe33eb73a3e70c] stays."
    )
    normalized = _normalize_citation_brackets(text)
    assert "【" not in normalized and "】" not in normalized
    assert normalized.count("[23fe33eb73a3e70c]") == 2


def test_graph_entity_filter():
    from rag_studio.graph_service import _is_usable_entity_name

    assert _is_usable_entity_name("Gulf Stream")
    assert _is_usable_entity_name("Solid-State Batteries")
    assert not _is_usable_entity_name("Solid")
    assert not _is_usable_entity_name("Why")
    assert not _is_usable_entity_name("Field Notes")
    assert not _is_usable_entity_name("ab")


def test_faiss_vector_store(platform):
    pytest.importorskip("faiss")
    client, _settings, _app = platform
    _register(client)
    ws = _workspace(client)
    kb_resp = client.post(
        f"/api/v1/workspaces/{ws['id']}/knowledge-bases",
        json={"name": "Faiss KB", "vector_store": "faiss"},
    )
    assert kb_resp.status_code == 201, kb_resp.text
    kb = kb_resp.json()
    up = client.post(
        f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/documents",
        files={"file": ("notes.txt", io.BytesIO(DOC_TEXT.encode()), "text/plain")},
    )
    assert up.status_code == 202, up.text
    job = _wait_job(client, ws["id"], up.json()["job"]["id"])
    assert job["status"] == "completed", job
    ask = client.post(
        f"/api/v1/workspaces/{ws['id']}/rag/ask",
        json={
            "kb_id": kb["id"],
            "query": "What is the capital of France?",
            "config": {"strategy": "dense"},
        },
    )
    assert ask.status_code == 200, ask.text
    assert ask.json()["citations"] and ask.json()["citations"][0]["supported"] is True


def test_qdrant_adapter_rest_contract(platform, monkeypatch):
    import httpx

    import rag_studio.vectorstore as vs
    from rag_studio.models import DocumentChunk
    from rag_studio.vectorstore import QdrantAdapter, VectorRecord

    client, _settings, app = platform
    _register(client)
    ws = _workspace(client)
    kb, doc = _make_kb_with_doc(client, ws["id"], DOC_TEXT)

    db = app.state.session_factory()
    try:
        rows = db.query(DocumentChunk).filter(DocumentChunk.kb_id == kb["id"]).all()
        records = [
            VectorRecord(
                chunk_db_id=r.id,
                chunk_id=r.chunk_id,
                embedding=list(r.embedding or []),
                workspace_id=ws["id"],
                kb_id=kb["id"],
                document_id=doc["id"],
                metadata={"document_id": doc["id"]},
            )
            for r in rows
            if r.embedding
        ]
        assert records
        calls: list[tuple[str, str]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append((request.method, request.url.path))
            if request.url.path.endswith("/points/search"):
                first = records[0]
                return httpx.Response(
                    200,
                    json={
                        "result": [
                            {
                                "score": 0.91,
                                "payload": {
                                    "chunk_db_id": first.chunk_db_id,
                                    "chunk_id": first.chunk_id,
                                    "workspace_id": ws["id"],
                                    "kb_id": kb["id"],
                                    "document_id": doc["id"],
                                },
                            }
                        ]
                    },
                )
            return httpx.Response(
                200, json={"status": "ok", "result": {"points_count": len(records)}}
            )

        real_client = httpx.Client
        monkeypatch.setattr(
            vs.httpx,
            "Client",
            lambda *a, **k: real_client(
                transport=httpx.MockTransport(handler), timeout=k.get("timeout", 30)
            ),
        )
        adapter = QdrantAdapter("http://qdrant.test")
        created = adapter.create_collection(
            db, workspace_id=ws["id"], kb_id=kb["id"], dim=len(records[0].embedding)
        )
        assert created["name"].startswith("kb_")
        assert adapter.upsert(db, records) == len(records)
        db.commit()
        hits = adapter.search(db, records[0].embedding, workspace_id=ws["id"], kb_id=kb["id"], k=5)
        assert hits and hits[0].chunk_id == records[0].chunk_id
        assert hits[0].metadata["workspace_id"] == ws["id"]
        info = adapter.info(db, workspace_id=ws["id"], kb_id=kb["id"])
        assert info["count"] == len(records)
        assert any(path.endswith("/points") for _m, path in calls)
        assert any(path.endswith("/points/search") for _m, path in calls)
    finally:
        db.close()


def test_usage_and_audit(platform):
    client, _s, _app = platform
    _register(client)
    ws = _workspace(client)
    _kb, _doc = _make_kb_with_doc(client, ws["id"], DOC_TEXT)
    usage = client.get(f"/api/v1/workspaces/{ws['id']}/usage")
    assert usage.status_code == 200
    assert usage.json()["total"]["requests"] >= 1
    audit = client.get(f"/api/v1/workspaces/{ws['id']}/audit-logs")
    assert audit.status_code == 200
    assert any(entry["action"] == "document.uploaded" for entry in audit.json())


def _upload_doc(client: TestClient, workspace_id: str, kb_id: str, text: str, filename: str):
    up = client.post(
        f"/api/v1/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents",
        files={"file": (filename, io.BytesIO(text.encode()), "text/plain")},
    )
    assert up.status_code == 202, up.text
    job = _wait_job(client, workspace_id, up.json()["job"]["id"])
    assert job["status"] == "completed", job
    return up.json()["document"]


def test_insights_contradictions_topics_timeline_and_gaps(platform):
    client, _s, _app = platform
    _register(client)
    ws = _workspace(client)
    kb_resp = client.post(
        f"/api/v1/workspaces/{ws['id']}/knowledge-bases", json={"name": "Insights KB"}
    )
    assert kb_resp.status_code == 201, kb_resp.text
    kb = kb_resp.json()
    _upload_doc(
        client,
        ws["id"],
        kb["id"],
        "Treatment X reduced hospital admissions by 12 percent in the 2020 multicentre "
        "trial enrolling 800 patients with heart failure. Clinicians reported fewer "
        "emergency visits during follow up.",
        "trial-a.txt",
    )
    _upload_doc(
        client,
        ws["id"],
        kb["id"],
        "Treatment X reduced hospital admissions by 41 percent in the 2020 multicentre "
        "trial enrolling 800 patients with heart failure. Clinicians reported fewer "
        "emergency visits during follow up.",
        "trial-b.txt",
    )
    _upload_doc(
        client,
        ws["id"],
        kb["id"],
        "In 2020 gardeners planted tomatoes in raised beds. In 2023 gardeners planted "
        "peppers and cucumbers in raised beds and tomato harvests improved soil "
        "health in 2023 gardens everywhere across the valley region.",
        "garden.txt",
    )
    _upload_doc(
        client,
        ws["id"],
        kb["id"],
        "github.com/example-user/sdp400-project\n"
        "https://example.com/reports/2024-annual-review\n"
        "www.example.org/team/profiles/aminul01\n"
        "linkedin.com/in/example-user-400\n",
        "links.txt",
    )
    base = f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/insights"

    contradictions = client.get(f"{base}/contradictions")
    assert contradictions.status_code == 200, contradictions.text
    body = contradictions.json()
    assert body["stats"]["contradictions"] >= 1
    assert body["contradictions"], body["stats"]
    pair_files = {
        body["contradictions"][0]["left"]["filename"],
        body["contradictions"][0]["right"]["filename"],
    }
    assert pair_files == {"trial-a.txt", "trial-b.txt"}
    # Regression (found live): URL/fragment lines must never surface as
    # contradictions — their embedded numbers are not claims.
    assert body["stats"]["contradictions"] == len(body["contradictions"])
    assert body["stats"]["fragment_claims_filtered"] >= 1
    for item in body["contradictions"]:
        assert "github.com" not in item["left"]["text"]
        assert "github.com" not in item["right"]["text"]

    topics = client.get(f"{base}/topics")
    assert topics.status_code == 200, topics.text
    tbody = topics.json()
    assert tbody["topics"], tbody
    assert all(t["label"] and t["terms"] for t in tbody["topics"])
    assert all(t["representative_chunks"] for t in tbody["topics"])

    timeline = client.get(f"{base}/timeline")
    assert timeline.status_code == 200, timeline.text
    tl = timeline.json()
    years = [row["year"] for row in tl["timeline"]]
    assert 2020 in years and 2023 in years
    assert {"from_year": 2021, "to_year": 2022} in tl["coverage_gaps"]

    answered = client.post(
        f"/api/v1/workspaces/{ws['id']}/rag/ask",
        json={"kb_id": kb["id"], "query": "What did the trial report about hospital admissions?"},
    )
    assert answered.status_code == 200, answered.text
    assert answered.json()["abstained"] is False
    answered_confidence = answered.json()["confidence"]
    assert 0.0 < answered_confidence <= 1.0

    unanswered = client.post(
        f"/api/v1/workspaces/{ws['id']}/rag/ask",
        json={"kb_id": kb["id"], "query": "What is the population of the Mars colonies?"},
    )
    assert unanswered.status_code == 200, unanswered.text
    assert unanswered.json()["abstained"] is True
    assert unanswered.json()["confidence"] < answered_confidence

    gaps = client.get(f"{base}/gaps")
    assert gaps.status_code == 200, gaps.text
    gbody = gaps.json()
    assert any("Mars colonies" in q["question"] for q in gbody["unanswered_questions"]), gbody
    assert gbody["summary"]["unanswered_topics"] >= 1
    assert gbody["never_retrieved"]["of_chunks"] >= 1


def test_single_container_static_serving(tmp_path):
    """Free-tier single-container mode: API serves the built SPA itself."""
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<html><body>spa-index</body></html>")
    (static_dir / "asset.txt").write_text("asset-body")
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'studio.db'}",
        data_dir=tmp_path / "data",
        jwt_secret="test-secret",
        encryption_key_b64=base64.b64encode(b"\x01" * 32).decode(),
        rate_limit_per_minute=10000,
        static_dir=static_dir,
    )
    client = TestClient(create_app(settings))
    root = client.get("/")
    assert root.status_code == 200
    assert "spa-index" in root.text
    asset = client.get("/asset.txt")
    assert asset.status_code == 200 and asset.text == "asset-body"
    # API routes still take precedence over the static mount.
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/api/v1/auth/me").status_code == 401


def test_insights_research_brief_and_tenant_isolation(platform):
    client, _s, app = platform
    _register(client)
    ws = _workspace(client)
    kb, _doc = _make_kb_with_doc(client, ws["id"], DOC_TEXT)

    brief = client.post(
        f"/api/v1/workspaces/{ws['id']}/insights/research-brief",
        json={"question": "What is the capital of France?", "kb_ids": [kb["id"]]},
    )
    assert brief.status_code == 200, brief.text
    bbody = brief.json()
    assert bbody["sources"] == ["notes.txt"]
    assert bbody["passages"] >= 1
    assert bbody["evidence_map"]["stats"]["claims"] >= 1
    assert bbody["brief"]

    other = TestClient(app)
    _register(other, email="mallory@example.com", name="Mallory")
    other_ws = _workspace(other)
    leak = other.get(
        f"/api/v1/workspaces/{other_ws['id']}/knowledge-bases/{kb['id']}/insights/gaps"
    )
    assert leak.status_code == 404, leak.text
    foreign_brief = other.post(
        f"/api/v1/workspaces/{other_ws['id']}/insights/research-brief",
        json={"question": "What is the capital of France?", "kb_ids": [kb["id"]]},
    )
    assert foreign_brief.status_code == 404, foreign_brief.text
