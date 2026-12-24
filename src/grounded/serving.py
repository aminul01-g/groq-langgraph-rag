"""HTTP serving layer: typed contracts, observability, fail-closed guards.

Design notes:

- The app factory takes an already-built pipeline, so tests inject fakes and
  the CLI wires real components. Nothing is constructed at import time.
- Every response carries an ``X-Request-Id``; structured logs use the same id
  (question text itself is never logged — only its length — to avoid PII in
  logs).
- Rate limiting is an in-process sliding window per client IP. It protects a
  single instance; horizontal deployments must move it to the gateway/Redis.
- Handler timeouts are enforced with ``asyncio.wait_for`` around the sync
  pipeline; a timeout returns 504 rather than holding the worker.
- Readiness reflects corpus state: an empty index serves 503 on ``/readyz``
  and ``/ask`` instead of confident nonsense.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from grounded.chunking import chunk_document
from grounded.demo_page import DEMO_HTML
from grounded.embeddings import Embedder
from grounded.evidence import build_evidence_map
from grounded.generation import Generator, OpenAICompatibleGenerator, TemplateGenerator
from grounded.pipeline import GroundedPipeline, build_searcher
from grounded.tracing import JsonlTracer, summarize_spans

logger = logging.getLogger("grounded.serving")

_LATENCY_BUCKETS = (0.005, 0.01, 0.05, 0.1, 0.5, 1.0, 5.0)


class JsonFormatter(logging.Formatter):
    """One JSON object per log line, with the request id when present."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        request_id = getattr(record, "request_id", None)
        if request_id:
            payload["request_id"] = request_id
        for key in ("route", "abstained", "latency_ms", "question_chars", "status"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload)


@dataclass
class MetricsRegistry:
    """Minimal in-process Prometheus-compatible counters/histogram."""

    ask_total: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    abstain_total: int = 0
    prompt_tokens_total: int = 0
    completion_tokens_total: int = 0
    cost_usd_total: float = 0.0
    latency_observations: deque[float] = field(default_factory=lambda: deque(maxlen=10_000))

    def observe_ask(self, *, route: str, abstained: bool, latency_s: float, answer: Any) -> None:
        self.ask_total[route] += 1
        if abstained:
            self.abstain_total += 1
        self.latency_observations.append(latency_s)
        if answer is not None:
            self.prompt_tokens_total += int(getattr(answer, "prompt_tokens", 0))
            self.completion_tokens_total += int(getattr(answer, "completion_tokens", 0))
            self.cost_usd_total += float(getattr(answer, "cost_usd", 0.0))

    def render(self) -> str:
        lines: list[str] = []
        lines.append("# HELP grounded_ask_total Ask requests by route")
        lines.append("# TYPE grounded_ask_total counter")
        for route, count in sorted(self.ask_total.items()):
            lines.append(f'grounded_ask_total{{route="{route}"}} {count}')
        lines.append("# HELP grounded_ask_abstain_total Abstained answers")
        lines.append("# TYPE grounded_ask_abstain_total counter")
        lines.append(f"grounded_ask_abstain_total {self.abstain_total}")
        lines.append("# HELP grounded_tokens_total Tokens by direction")
        lines.append("# TYPE grounded_tokens_total counter")
        lines.append(f'grounded_tokens_total{{direction="prompt"}} {self.prompt_tokens_total}')
        lines.append(
            f'grounded_tokens_total{{direction="completion"}} {self.completion_tokens_total}'
        )
        lines.append("# HELP grounded_cost_usd_total Cumulative generation cost (USD)")
        lines.append("# TYPE grounded_cost_usd_total counter")
        lines.append(f"grounded_cost_usd_total {self.cost_usd_total:.6f}")
        lines.append("# HELP grounded_ask_latency_seconds Ask latency histogram")
        lines.append("# TYPE grounded_ask_latency_seconds histogram")
        obs = list(self.latency_observations)
        for bound in _LATENCY_BUCKETS:
            lines.append(
                f'grounded_ask_latency_seconds_bucket{{le="{bound}"}} '
                f"{sum(1 for value in obs if value <= bound)}"
            )
        lines.append(f'grounded_ask_latency_seconds_bucket{{le="+Inf"}} {len(obs)}')
        lines.append(f"grounded_ask_latency_seconds_sum {sum(obs):.6f}")
        lines.append(f"grounded_ask_latency_seconds_count {len(obs)}")
        return "\n".join(lines) + "\n"


@dataclass
class RateLimiter:
    """Sliding-window limiter: at most ``limit`` requests per 60s per key.

    Idle keys are evicted so a long-running process cannot grow without bound
    from many distinct client addresses.
    """

    limit_per_minute: int = 60
    max_tracked_keys: int = 4096
    _hits: dict[str, deque[float]] = field(default_factory=lambda: defaultdict(deque))

    def allow(self, key: str, *, now: float | None = None) -> bool:
        moment = time.monotonic() if now is None else now
        window = self._hits[key]
        cutoff = moment - 60.0
        while window and window[0] <= cutoff:
            window.popleft()
        if len(window) >= self.limit_per_minute:
            return False
        window.append(moment)
        if len(self._hits) > self.max_tracked_keys:
            self._evict_idle(cutoff)
        return True

    def _evict_idle(self, cutoff: float) -> None:
        """Drop keys whose window is empty or entirely expired."""
        stale = [key for key, window in self._hits.items() if not window or window[-1] <= cutoff]
        for key in stale:
            del self._hits[key]


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class CitationOut(BaseModel):
    sentence: str
    chunk_id: str | None
    supported: bool
    reason: str


class HitOut(BaseModel):
    chunk_id: str
    doc_id: str
    score: float
    rank: int


class AskResponse(BaseModel):
    request_id: str
    route: str
    answer: str
    abstained: bool
    model: str
    citations: list[CitationOut]
    hits: list[HitOut]
    timings_ms: dict[str, float]


class EvidenceRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=8, ge=1, le=20)


class EvidenceClaimOut(BaseModel):
    text: str
    docId: str
    chunkId: str
    start: int
    end: int
    polarity: int
    numbers: list[float]


class EvidenceLinkOut(BaseModel):
    left: int
    right: int
    relation: str
    overlap: float
    reasons: list[str]


class EvidenceClusterOut(BaseModel):
    label: str
    claims: list[int]
    hasConflict: bool
    links: list[EvidenceLinkOut]
    stanceCounts: dict[str, int]


class EvidenceResponse(BaseModel):
    request_id: str
    query: str
    claims: list[EvidenceClaimOut]
    links: list[EvidenceLinkOut]
    clusters: list[EvidenceClusterOut]
    stats: dict[str, int]
    truncated: bool


def build_pipeline(
    corpus_dir: Path, *, embedder: Embedder, generator: Generator
) -> tuple[GroundedPipeline, int]:
    chunks = []
    for path in sorted(corpus_dir.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".txt"}:
            chunks.extend(chunk_document(path.stem, path.read_text(encoding="utf-8")))
    return GroundedPipeline(build_searcher(chunks, embedder), generator), len(chunks)


def make_generator(kind: str) -> Generator:
    if kind == "llm":
        import os

        base_url = os.environ.get("LLM_BASE_URL", "https://openrouter.ai/api/v1")
        model = os.environ.get("LLM_MODEL", "nvidia/nemotron-3.5-lightning:free")
        key = os.environ.get("LLM_API_KEY") or os.environ.get("OPENROUTER_API_KEY", "")
        return OpenAICompatibleGenerator(base_url=base_url, model=model, api_key=key)
    return TemplateGenerator()


def create_app(
    pipeline: GroundedPipeline,
    *,
    chunk_count: int,
    rate_limit_per_minute: int = 60,
    timeout_s: float = 30.0,
    cors_origins: tuple[str, ...] = ("*",),
    tracer: Any = None,
) -> FastAPI:
    app = FastAPI(title="grounded-rag", version="0.1.0")
    # Split-host deploys (e.g. Cloudflare Pages UI -> this API) need CORS;
    # same-origin deploys are unaffected. Default allows any origin for the
    # demo; set GROUNDED_CORS_ORIGINS to restrict.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cors_origins),
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Request-Id"],
    )
    metrics = MetricsRegistry()
    limiter = RateLimiter(limit_per_minute=max(rate_limit_per_minute, 1))
    ready = chunk_count > 0
    app.state.metrics = metrics
    app.state.ready = ready
    app.state.chunk_count = chunk_count

    @app.middleware("http")
    async def request_context(request: Request, call_next: Any) -> Any:
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response

    @app.get("/", response_class=HTMLResponse)
    async def demo() -> str:
        return DEMO_HTML

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> JSONResponse:
        if not ready:
            return JSONResponse(
                status_code=503, content={"status": "not_ready", "chunks": chunk_count}
            )
        return JSONResponse(content={"status": "ready", "chunks": chunk_count})

    @app.get("/metrics", response_class=PlainTextResponse)
    async def metrics_endpoint() -> str:
        return metrics.render()

    @app.get("/v1/traces/summary")
    async def traces_summary() -> dict[str, Any]:
        if tracer is None:
            return {"enabled": False}
        return {"enabled": True, **summarize_spans(tracer.spans())}

    @app.post("/ask", response_model=AskResponse)
    async def ask(payload: AskRequest, request: Request) -> Any:
        request_id: str = getattr(request.state, "request_id", uuid.uuid4().hex[:16])
        client = request.client.host if request.client else "unknown"
        if not limiter.allow(client):
            return JSONResponse(
                status_code=429,
                content={"error": "rate_limited", "request_id": request_id},
                headers={"Retry-After": "60"},
            )
        if not ready:
            return JSONResponse(
                status_code=503,
                content={"error": "not_ready", "request_id": request_id},
            )
        started = time.perf_counter()
        try:
            trace = await asyncio.wait_for(
                asyncio.to_thread(pipeline.ask, payload.question), timeout=timeout_s
            )
        except TimeoutError:
            latency_ms = (time.perf_counter() - started) * 1000.0
            metrics.observe_ask(
                route="timeout", abstained=True, latency_s=latency_ms / 1000.0, answer=None
            )
            logger.warning(
                "ask timeout request_id=%s", request_id, extra={"request_id": request_id}
            )
            return JSONResponse(
                status_code=504,
                content={"error": "timeout", "request_id": request_id},
            )
        latency_s = time.perf_counter() - started
        answer = trace.answer
        metrics.observe_ask(
            route=trace.route,
            abstained=answer.abstained if answer else True,
            latency_s=latency_s,
            answer=answer,
        )
        if tracer is not None:
            tracer.record(trace, latency_s=latency_s, request_id=request_id)
        logger.info(
            "ask route=%s abstained=%s latency_ms=%.1f question_chars=%d",
            trace.route,
            answer.abstained if answer else True,
            latency_s * 1000.0,
            len(payload.question),
            extra={
                "request_id": request_id,
                "route": trace.route,
                "abstained": answer.abstained if answer else True,
                "latency_ms": round(latency_s * 1000.0, 1),
                "question_chars": len(payload.question),
                "status": 200,
            },
        )
        return AskResponse(
            request_id=request_id,
            route=trace.route,
            answer=answer.text if answer else "",
            abstained=answer.abstained if answer else True,
            model=answer.model if answer else "",
            citations=[
                CitationOut(
                    sentence=c.sentence,
                    chunk_id=c.chunk_id,
                    supported=c.supported,
                    reason=c.reason,
                )
                for c in (answer.citations if answer else [])
            ],
            hits=[
                HitOut(
                    chunk_id=h.chunk.chunk_id,
                    doc_id=h.chunk.doc_id,
                    score=h.score,
                    rank=h.rank,
                )
                for h in trace.hits
            ],
            timings_ms=trace.timings_ms,
        )

    @app.post("/evidence", response_model=EvidenceResponse)
    async def evidence(payload: EvidenceRequest, request: Request) -> Any:
        """Claim-level evidence map for a question (deterministic, no generation)."""
        request_id: str = getattr(request.state, "request_id", uuid.uuid4().hex[:16])
        client = request.client.host if request.client else "unknown"
        if not limiter.allow(client):
            return JSONResponse(
                status_code=429,
                content={"error": "rate_limited", "request_id": request_id},
                headers={"Retry-After": "60"},
            )
        if not ready:
            return JSONResponse(
                status_code=503,
                content={"error": "not_ready", "request_id": request_id},
            )
        try:
            hits = await asyncio.wait_for(
                asyncio.to_thread(pipeline.retrieve, payload.question, payload.top_k),
                timeout=timeout_s,
            )
        except TimeoutError:
            return JSONResponse(
                status_code=504,
                content={"error": "timeout", "request_id": request_id},
            )
        evidence_map = build_evidence_map(payload.question, hits)
        payload_dict = evidence_map.to_dict()
        return EvidenceResponse(
            request_id=request_id,
            query=payload_dict["query"],
            claims=payload_dict["claims"],
            links=payload_dict["links"],
            clusters=payload_dict["clusters"],
            stats=payload_dict["stats"],
            truncated=payload_dict["truncated"],
        )

    return app


def _cors_origins_from_env() -> tuple[str, ...]:
    """Read GROUNDED_CORS_ORIGINS (comma-separated); '*' when unset."""
    raw = os.environ.get("GROUNDED_CORS_ORIGINS", "").strip()
    if not raw:
        return ("*",)
    return tuple(origin.strip() for origin in raw.split(",") if origin.strip())


def main() -> None:
    import argparse
    import os

    parser = argparse.ArgumentParser(prog="grounded-serve")
    parser.add_argument(
        "--corpus", type=Path, default=Path(os.environ.get("GROUNDED_CORPUS", "eval/corpus"))
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--embedder", choices=["fastembed", "hashing"], default="fastembed")
    parser.add_argument("--generator", choices=["template", "llm"], default="template")
    parser.add_argument("--rate-limit-per-minute", type=int, default=60)
    parser.add_argument("--timeout-s", type=float, default=30.0)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler()])
    root = logging.getLogger()
    for handler in root.handlers:
        handler.setFormatter(JsonFormatter())

    from grounded.embeddings import FastEmbedEmbedder, HashingEmbedder

    embedder = HashingEmbedder() if args.embedder == "hashing" else FastEmbedEmbedder()
    pipeline, count = build_pipeline(
        args.corpus, embedder=embedder, generator=make_generator(args.generator)
    )
    trace_dir = os.environ.get("GROUNDED_TRACE_DIR", "").strip()
    tracer = JsonlTracer(trace_dir) if trace_dir else None
    app = create_app(
        pipeline,
        chunk_count=count,
        rate_limit_per_minute=args.rate_limit_per_minute,
        timeout_s=args.timeout_s,
        cors_origins=_cors_origins_from_env(),
        tracer=tracer,
    )
    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
