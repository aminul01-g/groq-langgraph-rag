"""MCP server exposing the grounded-QA core to other agents.

Three tools:
  * ``search_documents``   — hybrid retrieval over the corpus, no generation
  * ``answer_question``    — grounded answer with validated citations (or abstention)
  * ``evaluate_grounding`` — run the labelled eval set and return the metrics

Run over stdio (default, for Claude Code / Codex / Cursor / Hermes):

    grounded-mcp
    python -m grounded.mcp_server --corpus eval/corpus

Or over streamable HTTP:

    python -m grounded.mcp_server --transport streamable-http --port 8765

Environment:
    GROUNDED_CORPUS      corpus directory (default: <repo>/eval/corpus)
    GROUNDED_DATASET     labelled eval JSONL (default: <repo>/eval/labelled_dataset.jsonl)
    GROUNDED_TRACE_DIR   JSONL trace output dir (default: <repo>/var/traces)
    GROUNDED_EMBEDDER    fastembed (default) | hashing
    GROUNDED_GENERATOR   template (default, offline) | llm (LLM_* env, OpenAI-compatible)
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any, cast

from mcp.server.mcpserver import MCPServer

from grounded.chunking import chunk_document
from grounded.embeddings import FastEmbedEmbedder, HashingEmbedder
from grounded.evaluation import evaluate_pipeline, load_dataset
from grounded.generation import Generator, OpenAICompatibleGenerator, TemplateGenerator
from grounded.pipeline import GroundedPipeline, PipelineConfig, build_searcher
from grounded.tracing import JsonlTracer

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CORPUS = Path(os.environ.get("GROUNDED_CORPUS", str(REPO_ROOT / "eval" / "corpus")))
DEFAULT_DATASET = Path(
    os.environ.get("GROUNDED_DATASET", str(REPO_ROOT / "eval" / "labelled_dataset.jsonl"))
)
DEFAULT_TRACE_DIR = Path(os.environ.get("GROUNDED_TRACE_DIR", str(REPO_ROOT / "var" / "traces")))

mcp = MCPServer(
    name="grounded-rag",
    instructions=(
        "Citation-verified retrieval over a document corpus. Use search_documents to inspect "
        "evidence, answer_question for a grounded answer (it abstains when evidence is "
        "insufficient), and evaluate_grounding to measure the pipeline on the labelled set."
    ),
    version="0.1.0",
)

_state: dict[str, Any] = {"chunks": None, "embedder": None, "pipelines": {}, "tracer": None}


def _reset_state() -> None:
    """Drop cached chunks/pipelines/tracer (tests change env vars between imports)."""
    _state.update({"chunks": None, "embedder": None, "pipelines": {}, "tracer": None})


# ---- lazy construction ---------------------------------------------------
def _load_chunks() -> list[Any]:
    cached = _state["chunks"]
    if cached is not None:
        return cast("list[Any]", cached)
    corpus = Path(os.environ.get("GROUNDED_CORPUS", str(DEFAULT_CORPUS)))
    chunks: list[Any] = []
    if not corpus.is_dir():
        raise ValueError(f"corpus directory not found: {corpus}")
    for path in sorted(corpus.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".txt"}:
            chunks.extend(chunk_document(path.stem, path.read_text(encoding="utf-8")))
    if not chunks:
        raise ValueError(f"no .md/.txt documents found under {corpus}")
    _state["chunks"] = chunks
    return chunks


def _embedder() -> Any:
    if _state["embedder"] is None:
        kind = os.environ.get("GROUNDED_EMBEDDER", "fastembed")
        _state["embedder"] = HashingEmbedder() if kind == "hashing" else FastEmbedEmbedder()
    return cast("Any", _state["embedder"])


def _generator() -> Generator:
    if os.environ.get("GROUNDED_GENERATOR", "template") == "llm":
        return OpenAICompatibleGenerator(
            base_url=os.environ.get("LLM_BASE_URL", "https://openrouter.ai/api/v1"),
            model=os.environ.get("LLM_MODEL", "openai/gpt-oss-120b"),
            api_key=os.environ.get("LLM_API_KEY") or os.environ.get("OPENROUTER_API_KEY", ""),
        )
    return TemplateGenerator()


def _pipeline(k: int) -> GroundedPipeline:
    k = max(1, min(int(k), 20))
    pipelines = cast("dict[int, GroundedPipeline]", _state["pipelines"])
    if k not in pipelines:
        chunks = _load_chunks()
        pipelines[k] = GroundedPipeline(
            build_searcher(chunks, _embedder()),
            _generator(),
            PipelineConfig(top_k=k),
        )
    return pipelines[k]


def _tracer() -> JsonlTracer:
    tracer = _state["tracer"]
    if tracer is None:
        tracer = JsonlTracer(
            Path(os.environ.get("GROUNDED_TRACE_DIR", str(DEFAULT_TRACE_DIR))),
            service="grounded-mcp",
        )
        _state["tracer"] = tracer
    return cast("JsonlTracer", tracer)


# ---- tools ---------------------------------------------------------------
@mcp.tool()
def search_documents(query: str, k: int = 5) -> dict[str, Any]:
    """Retrieve the top-k evidence chunks for a query. No answer is generated.

    Returns hits with chunk id, source document, score, rank and a text preview.
    Use this to inspect what the corpus actually says before asking for an answer.
    """
    pipeline = _pipeline(k)
    hits = pipeline.retrieve(query, k=max(1, min(int(k), 20)))
    return {
        "query": query,
        "k": k,
        "hits": [
            {
                "chunk_id": h.chunk.chunk_id,
                "doc_id": h.chunk.doc_id,
                "score": round(float(h.score), 4),
                "rank": h.rank,
                "preview": h.chunk.text[:400],
            }
            for h in hits
        ],
    }


@mcp.tool()
def answer_question(question: str, k: int = 5) -> dict[str, Any]:
    """Answer a question with sentence-level validated citations.

    Every sentence is checked against the retrieved chunk it cites; unsupported
    sentences are dropped. When nothing survives validation the pipeline
    abstains (``abstained: true``) instead of returning an unsupported answer.
    """
    pipeline = _pipeline(k)
    trace = pipeline.ask(question)
    span = _tracer().record(trace, operation="ask")
    answer = trace.answer
    return {
        "question": question,
        "trace_id": span.trace_id,
        "route": trace.route,
        "abstained": bool(answer.abstained) if answer else True,
        "abstain_reason": trace.meta.get("abstain_reason"),
        "answer": (answer.text if answer else "") or "",
        "model": (answer.model if answer else "") or "",
        "citations": [
            {
                "sentence": c.sentence,
                "chunk_id": c.chunk_id,
                "supported": c.supported,
                "reason": c.reason,
            }
            for c in (answer.citations if answer else [])
        ],
        "hits": [
            {
                "chunk_id": h.chunk.chunk_id,
                "doc_id": h.chunk.doc_id,
                "score": round(float(h.score), 4),
            }
            for h in trace.hits
        ],
        "timings_ms": trace.timings_ms,
        "latency_ms": span.latency_ms,
    }


@mcp.tool()
def evaluate_grounding(dataset: str | None = None, limit: int = 25) -> dict[str, Any]:
    """Run the labelled evaluation set against the pipeline and return metrics.

    Reports answered rate on answerable questions, abstention rate on
    unanswerable ones, citation-support rate, token F1 and latency. ``dataset``
    is a JSONL path; defaults to eval/labelled_dataset.jsonl.
    """
    path = (
        Path(dataset) if dataset else Path(os.environ.get("GROUNDED_DATASET", str(DEFAULT_DATASET)))
    )
    if not path.exists():
        raise ValueError(f"dataset not found: {path}")
    cases = load_dataset(path)
    result = evaluate_pipeline(_pipeline(5), cases, limit=limit, tracer=_tracer())
    rows = result.pop("rows", [])
    return {
        "dataset": str(path),
        "limit": limit,
        **result,
        "worst_cases": sorted(
            rows, key=lambda r: (r["abstained"] == r["answerable"], -r["latency_ms"])
        )[:5],
    }


@mcp.resource("corpus://documents")
def list_documents() -> str:
    """List the documents currently loaded in the corpus."""
    docs: dict[str, int] = {}
    for chunk in _load_chunks():
        docs[chunk.doc_id] = docs.get(chunk.doc_id, 0) + 1
    lines = [f"{doc_id}\t{count} chunks" for doc_id, count in sorted(docs.items())]
    return f"{len(docs)} documents\n" + "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="grounded-mcp", description="MCP server for grounded RAG")
    parser.add_argument("--transport", choices=["stdio", "streamable-http", "sse"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    if args.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        mcp.run(transport=args.transport, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
