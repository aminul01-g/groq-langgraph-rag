"""Controlled agentic workflows over workspace knowledge bases.

When LangGraph is installed the workflow is a compiled StateGraph
(plan → retrieve → synthesize → finalize, with a bounded loop); otherwise
the same tool functions run in a deterministic loop. Either way: tools are
allowlisted (retrieve/evidence-map/structured chat only), execution is
step- and time-bounded, every step is recorded on the trace, and document
content can never widen tool permissions.
"""

from __future__ import annotations

import json
import time
from typing import TypedDict

from sqlalchemy.orm import Session

from grounded.evidence import build_evidence_map
from grounded.text import split_sentences
from grounded.types import Chunk as GroundedChunk
from grounded.types import Hit as GroundedHit
from rag_studio.models import Document, ExecutionTrace, KnowledgeBase
from rag_studio.providers import ProviderError
from rag_studio.resolvers import resolve_model
from rag_studio.retrieval import (
    _build_evidence,
    _chat,
    _normalize_citation_brackets,
    hit_to_dict,
    run_rag,
)


class AgentState(TypedDict, total=False):
    prompt: str
    subqueries: list[str]
    index: int
    hits: list
    steps: list
    answer: str
    evidence_map: dict | None


def _plan_subqueries(db, settings, *, workspace_id, model_id, prompt, task_type, user_id):
    if task_type in {"research", "report"}:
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
                        "content": "Split the research request into up to 3 focused search queries. Return ONLY a JSON array of strings.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                max_tokens=256,
            )
            parsed = json.loads(result.text[result.text.find("[") : result.text.rfind("]") + 1])
            queries = [str(q).strip() for q in parsed if str(q).strip()][:3]
            if queries:
                return queries
        except Exception:
            pass
    return [prompt]


def run_agent(
    db: Session,
    settings,
    *,
    workspace_id: str,
    kb_ids: list[str],
    task_type: str,
    prompt: str,
    model_id: str | None = None,
    user_id: str | None = None,
    max_steps: int = 12,
) -> dict:
    for kb_id in kb_ids:
        kb = db.get(KnowledgeBase, kb_id)
        if kb is None or kb.workspace_id != workspace_id:
            raise ProviderError("knowledge base not found in this workspace")
    deadline = time.monotonic() + 180.0
    steps: list[dict] = []
    all_hits: list = []
    seen_rows: set[str] = set()
    started = time.perf_counter()

    def retrieve_tool(query: str) -> list:
        outcome = run_rag(
            db,
            settings,
            workspace_id=workspace_id,
            kb_ids=kb_ids,
            query=query,
            config={"strategy": "hybrid", "top_k": 6, "grounded_mode": "assisted"},
            model_id=model_id,
            user_id=user_id,
            kind="agent_step",
        )
        new_hits = []
        for hit in outcome.hits:
            if hit.row.id not in seen_rows:
                seen_rows.add(hit.row.id)
                all_hits.append(hit)
                new_hits.append(hit)
        steps.append(
            {
                "tool": "retrieve_kb",
                "query": query,
                "hits": len(outcome.hits),
                "new_hits": len(new_hits),
                "trace_id": outcome.trace.id if outcome.trace else None,
            }
        )
        return new_hits

    def synthesize_tool() -> str:
        if not all_hits:
            return ""
        cfg = {
            "grounded_mode": "strict",
            "top_k": 6,
            "compress_context": False,
            "parent_child": False,
            "max_context_chars": 16000,
        }
        evidence_text, _kept = _build_evidence(db, all_hits[:10], cfg, prompt)
        if task_type == "summarize":
            instruction = (
                "Summarize the evidence faithfully. Cite chunk ids as [chunkid] after claims."
            )
        elif task_type == "compare":
            instruction = "Compare the documents/passages in the evidence. Cite chunk ids as [chunkid] after claims. Call out agreements and differences."
        elif task_type == "report":
            instruction = "Write a structured markdown research report from the evidence only. Cite chunk ids as [chunkid] after claims."
        elif task_type == "extract":
            instruction = 'Extract the requested structured information from the evidence. Return ONLY JSON matching the requested fields discussed in the task. Cite chunk ids inside a "_citations" array.'
        else:
            instruction = "Answer using ONLY the evidence. Cite chunk ids as [chunkid] after claims, or INSUFFICIENT_EVIDENCE."
        result, model, _p, _lat = _chat(
            db,
            settings,
            workspace_id=workspace_id,
            model_id=model_id,
            user_id=user_id,
            messages=[
                {"role": "system", "content": instruction},
                {"role": "user", "content": f"Evidence:\n{evidence_text}\n\nTask: {prompt}"},
            ],
            temperature=0.1,
            max_tokens=2048,
        )
        steps.append({"tool": "synthesize", "model": model.model_id, "chars": len(result.text)})
        text = _normalize_citation_brackets(result.text.strip())
        if "INSUFFICIENT_EVIDENCE" in text:
            # Never surface the raw sentinel to users. Summary-style tasks get
            # a deterministic extractive fallback over the retrieved passages;
            # question-answering tasks get a plain-language abstention.
            if task_type in {"summarize", "compare", "report"} and all_hits:
                picked = []
                for hit in all_hits[:3]:
                    sentences = [
                        s.strip() for s in split_sentences(hit.row.text) if len(s.strip()) > 30
                    ]
                    if sentences:
                        picked.append(f"{sentences[0]} [{hit.row.chunk_id}]")
                if picked:
                    steps.append({"tool": "extractive_fallback", "chunks": len(picked)})
                    return "Extractive summary of the retrieved passages:\n\n" + " ".join(picked)
            return "The agent could not find sufficient evidence in the selected knowledge bases to complete this task confidently."
        return text

    def contradiction_tool() -> dict:
        grounded_hits = [
            GroundedHit(
                chunk=GroundedChunk(
                    chunk_id=h.row.chunk_id,
                    doc_id=h.row.document_id,
                    text=h.row.text,
                    title=h.row.title,
                    start=h.row.start_offset,
                    end=h.row.end_offset,
                ),
                score=h.score,
                rank=h.rank,
                source=h.source,
            )
            for h in all_hits
        ]
        evidence_map = build_evidence_map(prompt, grounded_hits)
        steps.append({"tool": "evidence_map", "claims": evidence_map.stats})
        return evidence_map.to_dict()

    # --- LangGraph workflow when available, deterministic loop otherwise ----
    subqueries = _plan_subqueries(
        db,
        settings,
        workspace_id=workspace_id,
        model_id=model_id,
        prompt=prompt,
        task_type=task_type,
        user_id=user_id,
    )
    steps.insert(0, {"tool": "plan", "subqueries": subqueries})
    state: AgentState = {
        "prompt": prompt,
        "subqueries": subqueries,
        "index": 0,
        "hits": all_hits,
        "steps": steps,
    }

    def plan_node(st: AgentState) -> AgentState:
        return st

    def retrieve_node(st: AgentState) -> AgentState:
        if len(st.get("steps", [])) >= max_steps or time.monotonic() > deadline:
            st["index"] = len(st["subqueries"])
            return st
        query = st["subqueries"][st.get("index", 0)]
        retrieve_tool(query)
        st["index"] = st.get("index", 0) + 1
        st["hits"] = all_hits
        st["steps"] = steps
        return st

    def synthesize_node(st: AgentState) -> AgentState:
        if task_type == "contradiction":
            mapping = contradiction_tool()
            clusters = mapping.get("clusters", [])
            lines = [f"Evidence map: {mapping.get('stats', {})}"]
            for cluster in clusters:
                lines.append(
                    f"- {cluster.get('label')}: {cluster.get('stanceCounts', {})} claims={len(cluster.get('claims', []))}"
                )
            st["answer"] = "\n".join(lines)
            st["evidence_map"] = mapping
        elif task_type == "extract":
            st["answer"] = synthesize_tool()
        else:
            st["answer"] = synthesize_tool()
        st["steps"] = steps
        st["hits"] = all_hits
        return st

    def should_continue(st: AgentState) -> str:
        if (
            st.get("index", 0) < len(st.get("subqueries", []))
            and len(steps) < max_steps
            and time.monotonic() <= deadline
        ):
            return "retrieve"
        return "synthesize"

    graph_used = False
    try:
        from langgraph.graph import END, StateGraph

        graph = StateGraph(AgentState)
        graph.add_node("plan", plan_node)
        graph.add_node("retrieve", retrieve_node)
        graph.add_node("synthesize", synthesize_node)
        graph.set_entry_point("plan")
        graph.add_edge("plan", "retrieve")
        graph.add_conditional_edges(
            "retrieve", should_continue, {"retrieve": "retrieve", "synthesize": "synthesize"}
        )
        graph.add_edge("synthesize", END)
        compiled = graph.compile()
        state = compiled.invoke(state)
        graph_used = True
    except Exception:
        for query in subqueries:
            if len(steps) >= max_steps or time.monotonic() > deadline:
                break
            retrieve_tool(query)
        state["answer"] = synthesize_node(state).get("answer", "")

    answer = state.get("answer", "")
    filenames = {}
    if all_hits:
        for doc in (
            db.query(Document).filter(Document.id.in_({h.row.document_id for h in all_hits})).all()
        ):
            filenames[doc.id] = doc.filename
    hit_dicts = [hit_to_dict(h, filenames.get(h.row.document_id, "")) for h in all_hits]
    evidence_text, _kept = (
        _build_evidence(db, all_hits[:10], {"max_context_chars": 16000}, prompt)
        if all_hits
        else ("", [])
    )
    model_row = resolve_model(db, workspace_id=workspace_id, role="chat", model_id=model_id)
    trace = ExecutionTrace(
        workspace_id=workspace_id,
        kb_id=kb_ids[0] if kb_ids else None,
        kind="agent",
        query=prompt,
        strategy=f"agent:{task_type} langgraph={graph_used} steps<={max_steps}",
        model_id=model_row.id if model_row else None,
        model_name=model_row.model_id if model_row else "",
        params={
            "task_type": task_type,
            "kb_ids": kb_ids,
            "max_steps": max_steps,
            "langgraph": graph_used,
        },
        hits=hit_dicts,
        context=evidence_text[:20000],
        answer=answer,
        abstained=not bool(answer),
        timings_ms={"total_ms": round((time.perf_counter() - started) * 1000.0, 2)},
        stages=steps,
        error=None if answer else "agent produced no answer (no evidence or step limit)",
    )
    db.add(trace)
    db.flush()
    return {
        "answer": answer,
        "task_type": task_type,
        "trace_id": trace.id,
        "hits": hit_dicts,
        "steps": steps,
        "evidence_map": state.get("evidence_map"),
        "langgraph_used": graph_used,
        "model": model_row.model_id if model_row else "",
    }
