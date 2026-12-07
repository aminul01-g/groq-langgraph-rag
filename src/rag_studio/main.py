"""FastAPI application factory for RAG Studio.

Middleware: request IDs, JSON structured logging (question text and secrets
are never logged), in-process sliding-window rate limiting, permissive-local
CORS from configuration. Health/readiness/metrics endpoints are unauthenticated
by design (liveness only — no tenant data).
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass, field

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import func, select

import rag_studio.models  # noqa: F401
from rag_studio.config import Settings
from rag_studio.db import Base, make_session_factory
from rag_studio.models import ExecutionTrace, UsageRecord
from rag_studio.parsers import ParseError
from rag_studio.providers import ProviderError
from rag_studio.routes import auth_workspaces, chat_pipelines, knowledge, platform, providers_models
from rag_studio.security import redact

logger = logging.getLogger("rag_studio")


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in ("request_id", "status", "route"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload)


@dataclass
class RateLimiter:
    limit_per_minute: int = 300
    _hits: dict[str, deque[float]] = field(default_factory=lambda: defaultdict(deque))

    def allow(self, key: str, now: float | None = None) -> bool:
        moment = time.monotonic() if now is None else now
        window = self._hits[key]
        cutoff = moment - 60.0
        while window and window[0] <= cutoff:
            window.popleft()
        if len(window) >= self.limit_per_minute:
            return False
        window.append(moment)
        return True


def create_app(settings: Settings | None = None, *, create_tables: bool = True) -> FastAPI:
    settings = settings or Settings()
    engine, session_factory = make_session_factory(settings.database_url)
    if create_tables:
        Base.metadata.create_all(bind=engine)
    app = FastAPI(
        title="RAG Studio API",
        version="0.1.0",
        description="Provider-agnostic RAG platform: auth, workspaces, providers, knowledge bases, ingestion, retrieval, chat, pipelines, evaluation, agents, knowledge graph, developer APIs.",
    )
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.engine = engine
    app.state.rate_limiter = RateLimiter(limit_per_minute=max(1, settings.rate_limit_per_minute))

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-Id"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        limiter: RateLimiter = app.state.rate_limiter
        client_key = request.client.host if request.client else "unknown"
        if request.url.path.startswith("/api/") and not limiter.allow(client_key):
            return JSONResponse(
                status_code=429,
                content={"detail": "rate limit exceeded", "request_id": request_id},
                headers={"Retry-After": "60", "X-Request-Id": request_id},
            )
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        logger.info(
            "request path=%s status=%s ms=%.1f",
            request.url.path,
            response.status_code,
            (time.perf_counter() - started) * 1000.0,
            extra={
                "request_id": request_id,
                "status": response.status_code,
                "route": request.url.path,
            },
        )
        return response

    @app.exception_handler(ProviderError)
    async def provider_error_handler(_request: Request, exc: ProviderError):
        return JSONResponse(status_code=502, content={"detail": redact(str(exc), [])[:1000]})

    @app.exception_handler(ParseError)
    async def parse_error_handler(_request: Request, exc: ParseError):
        return JSONResponse(status_code=400, content={"detail": str(exc)[:1000]})

    app.include_router(auth_workspaces.router, prefix="/api/v1")
    app.include_router(auth_workspaces.ws_router, prefix="/api/v1")
    app.include_router(providers_models.router, prefix="/api/v1")
    app.include_router(knowledge.router, prefix="/api/v1")
    app.include_router(chat_pipelines.router, prefix="/api/v1")
    app.include_router(platform.router, prefix="/api/v1")

    @app.get("/", include_in_schema=False)
    def root():
        # Single-container deployments (e.g. free-tier hosts) serve the built
        # SPA from the API process itself; see RAG_STUDIO_STATIC_DIR.
        if settings.static_dir is not None:
            index = settings.static_dir / "index.html"
            if index.is_file():
                from fastapi.responses import FileResponse

                return FileResponse(index)
        return {"name": "RAG Studio API", "version": "0.1.0", "docs": "/docs", "health": "/healthz"}

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz():
        session = session_factory()
        try:
            session.execute(select(func.count()).select_from(UsageRecord))
            return {"status": "ready"}
        except Exception as exc:
            return JSONResponse(
                status_code=503, content={"status": "not_ready", "error": str(exc)[:200]}
            )
        finally:
            session.close()

    @app.get("/metrics", response_class=PlainTextResponse, include_in_schema=False)
    def metrics():
        session = session_factory()
        try:
            usage_count = session.scalar(select(func.count()).select_from(UsageRecord)) or 0
            trace_count = session.scalar(select(func.count()).select_from(ExecutionTrace)) or 0
            tokens = session.scalar(select(func.sum(UsageRecord.total_tokens))) or 0
        finally:
            session.close()
        return (
            "# HELP rag_studio_usage_records_total Local usage records\n"
            "# TYPE rag_studio_usage_records_total counter\n"
            f"rag_studio_usage_records_total {usage_count}\n"
            "# HELP rag_studio_traces_total Pipeline/RAG executions traced\n"
            "# TYPE rag_studio_traces_total counter\n"
            f"rag_studio_traces_total {trace_count}\n"
            "# HELP rag_studio_tokens_total Locally recorded tokens (estimated unless provider-reported)\n"
            "# TYPE rag_studio_tokens_total counter\n"
            f"rag_studio_tokens_total {int(tokens)}\n"
        )

    # Mounted last: API routes above take precedence; unknown paths fall back
    # to the SPA index (html=True), which is the desired behaviour for the
    # state-routed single-page frontend in single-container deployments.
    if settings.static_dir is not None and settings.static_dir.is_dir():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=str(settings.static_dir), html=True), name="static")

    return app


app = create_app()


def run() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler()])
    for handler in logging.getLogger().handlers:
        handler.setFormatter(_JsonFormatter())
    uvicorn.run("rag_studio.main:app", host="0.0.0.0", port=8000)


if __name__ == "__main__":  # pragma: no cover
    run()
