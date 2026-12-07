import React, { useEffect, useState } from "react";
import { Brain, CalendarRange, FileQuestion, GitCompareArrows, Play, Shapes } from "lucide-react";
import { get, post } from "../api";
import { Badge, EmptyState, ErrorBox, Field, Markdown, Skeleton } from "../components/ui";
import type { PageProps } from "../types";

type AnalysisKey = "contradictions" | "topics" | "gaps" | "timeline";

export default function InsightsPage({ workspaceId, toast }: PageProps) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [kbs, setKbs] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [kbId, setKbId] = useState("");
  const [busy, setBusy] = useState<AnalysisKey | "brief" | "">("");
  const [contradictions, setContradictions] = useState<any>(null);
  const [topics, setTopics] = useState<any>(null);
  const [gaps, setGaps] = useState<any>(null);
  const [timeline, setTimeline] = useState<any>(null);
  const [question, setQuestion] = useState("");
  const [briefModelId, setBriefModelId] = useState("");
  const [brief, setBrief] = useState<any>(null);

  useEffect(() => {
    (async () => {
      try {
        const [kbRows, ms] = await Promise.all([
          get(`/api/v1/workspaces/${workspaceId}/knowledge-bases`),
          get(`/api/v1/workspaces/${workspaceId}/models`),
        ]);
        setKbs(kbRows);
        setModels(ms);
        if (kbRows.length) setKbId(kbRows[0].id);
      } catch (err: any) {
        setError(err?.message || "Failed to load knowledge bases");
      } finally {
        setLoading(false);
      }
    })();
  }, [workspaceId]);

  async function runAnalysis(kind: AnalysisKey) {
    if (!kbId) {
      toast("Select a knowledge base first", "error");
      return;
    }
    setBusy(kind);
    setError("");
    try {
      const data = await get<any>(
        `/api/v1/workspaces/${workspaceId}/knowledge-bases/${kbId}/insights/${kind}`,
      );
      if (kind === "contradictions") setContradictions(data);
      if (kind === "topics") setTopics(data);
      if (kind === "gaps") setGaps(data);
      if (kind === "timeline") setTimeline(data);
    } catch (err: any) {
      setError(err?.message || "Analysis failed");
      toast(err?.message || "Analysis failed", "error");
    } finally {
      setBusy("");
    }
  }

  async function generateBrief(event: React.FormEvent) {
    event.preventDefault();
    if (!kbId) {
      toast("Select a knowledge base first", "error");
      return;
    }
    setBusy("brief");
    setError("");
    setBrief(null);
    try {
      const data = await post<any>(`/api/v1/workspaces/${workspaceId}/insights/research-brief`, {
        question,
        kb_ids: [kbId],
        model_id: briefModelId || undefined,
      });
      setBrief(data);
    } catch (err: any) {
      setError(err?.message || "Brief generation failed");
      toast(err?.message || "Brief generation failed", "error");
    } finally {
      setBusy("");
    }
  }

  function resetResults() {
    setContradictions(null);
    setTopics(null);
    setGaps(null);
    setTimeline(null);
    setBrief(null);
  }

  if (loading) return <Skeleton rows={5} />;

  const timelineMax = timeline
    ? Math.max(1, ...timeline.timeline.map((r: any) => r.chunks))
    : 1;

  return (
    <div className="stack">
      <ErrorBox error={error} />
      <section className="card">
        <h3>
          <Brain size={17} /> Knowledge intelligence
        </h3>
        <p className="muted small">
          Deterministic analyses over one knowledge base — contradiction detection from the
          claim-level evidence map, topic discovery, coverage gaps and temporal span — plus
          citation-grounded research briefs. Every finding links back to the exact passages
          it came from.
        </p>
        <div className="form-grid">
          <Field label="Knowledge base">
            <select
              value={kbId}
              onChange={(e) => {
                setKbId(e.target.value);
                resetResults();
              }}
            >
              {kbs.length === 0 && <option value="">No knowledge bases yet</option>}
              {kbs.map((kb) => (
                <option key={kb.id} value={kb.id}>
                  {kb.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Brief model (optional)">
            <select value={briefModelId} onChange={(e) => setBriefModelId(e.target.value)}>
              <option value="">Default chat model</option>
              {models
                .filter((m) => m.role === "chat")
                .map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.display_name || m.model_id}
                  </option>
                ))}
            </select>
          </Field>
        </div>
        <div className="row-wrap" style={{ marginTop: 8 }}>
          <button
            className="btn btn-primary"
            disabled={!kbId || busy !== ""}
            onClick={() => runAnalysis("contradictions")}
          >
            <GitCompareArrows size={15} />{" "}
            {busy === "contradictions" ? "Scanning…" : "Scan for contradictions"}
          </button>
          <button
            className="btn"
            disabled={!kbId || busy !== ""}
            onClick={() => runAnalysis("topics")}
          >
            <Shapes size={15} /> {busy === "topics" ? "Discovering…" : "Discover topics"}
          </button>
          <button
            className="btn"
            disabled={!kbId || busy !== ""}
            onClick={() => runAnalysis("gaps")}
          >
            <FileQuestion size={15} /> {busy === "gaps" ? "Analysing…" : "Find knowledge gaps"}
          </button>
          <button
            className="btn"
            disabled={!kbId || busy !== ""}
            onClick={() => runAnalysis("timeline")}
          >
            <CalendarRange size={15} /> {busy === "timeline" ? "Measuring…" : "Temporal coverage"}
          </button>
        </div>
      </section>

      {contradictions && (
        <section className="card">
          <h3>Contradictions</h3>
          <div className="row-wrap">
            <Badge tone={contradictions.stats.contradictions ? "warning" : "success"}>
              {contradictions.stats.contradictions} contradicting claim pairs
            </Badge>
            <Badge>{contradictions.stats.claims} claims</Badge>
            <Badge>{contradictions.stats.conflictingClusters} conflicting clusters</Badge>
            <Badge>{contradictions.chunks_scanned} chunks scanned</Badge>
            {contradictions.truncated && <Badge tone="warning">scan capped — truncated</Badge>}
          </div>
          <p className="muted small">{contradictions.method}</p>
          {contradictions.contradictions.length === 0 ? (
            <EmptyState
              title="No contradictions detected"
              hint="No claim pairs in this knowledge base disagree by polarity or numeric value. Agreement is not proof of correctness — check the sources."
            />
          ) : (
            <div className="stack" style={{ gap: 10 }}>
              {contradictions.contradictions.map((c: any, i: number) => (
                <div key={i} className="card" style={{ padding: 12 }}>
                  <div className="grid grid-2" style={{ gap: 10 }}>
                    {[c.left, c.right].map((claim: any, j: number) => (
                      <div key={j}>
                        <div className="row-wrap">
                          <strong className="small">{claim.filename || "document"}</strong>
                          {claim.page ? <Badge>page {claim.page}</Badge> : null}
                        </div>
                        <p style={{ margin: "6px 0" }}>{claim.text}</p>
                        <div className="mono muted small">[{claim.chunkId}]</div>
                      </div>
                    ))}
                  </div>
                  <p className="muted small" style={{ marginTop: 8 }}>
                    {(c.reasons || []).join(" · ")}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {topics && (
        <section className="card">
          <h3>Topics</h3>
          <p className="muted small">
            {topics.method} Considered {topics.chunks_considered} chunks
            {topics.truncated ? " (capped)" : ""} · {topics.singleton_chunks} singleton chunks
            not grouped.
          </p>
          {topics.topics.length === 0 ? (
            <EmptyState
              title="No multi-chunk topics"
              hint="Chunks did not cluster above the similarity threshold. Add more related documents or check chunking size."
            />
          ) : (
            <div className="stack" style={{ gap: 10 }}>
              {topics.topics.map((t: any, i: number) => (
                <div key={i} className="card" style={{ padding: 12 }}>
                  <div className="row-wrap">
                    <strong>{t.label}</strong>
                    <Badge>{t.chunk_count} chunks</Badge>
                    <Badge>
                      {t.document_count} document{t.document_count === 1 ? "" : "s"}
                    </Badge>
                    {t.document_count === 1 && <Badge tone="warning">single source</Badge>}
                  </div>
                  <div className="row-wrap" style={{ marginTop: 6 }}>
                    {t.terms.map((term: string) => (
                      <Badge key={term}>{term}</Badge>
                    ))}
                  </div>
                  {t.documents.length > 0 && (
                    <p className="muted small">Documents: {t.documents.join(", ")}</p>
                  )}
                  {t.representative_chunks.map((rc: any, j: number) => (
                    <p key={j} className="small" style={{ marginTop: 4 }}>
                      <span className="mono muted">
                        [{rc.chunk_id}] {rc.filename}
                        {rc.page ? ` · page ${rc.page}` : ""}
                      </span>
                      <br />
                      {rc.excerpt}…
                    </p>
                  ))}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {gaps && (
        <section className="card">
          <h3>Knowledge gaps</h3>
          <div className="row-wrap">
            <Badge tone={gaps.summary.unanswered_topics ? "warning" : "success"}>
              {gaps.summary.unanswered_topics} unanswered question
              {gaps.summary.unanswered_topics === 1 ? "" : "s"}
            </Badge>
            <Badge tone={gaps.summary.failed_documents ? "danger" : "neutral"}>
              {gaps.summary.failed_documents} failed documents
            </Badge>
            <Badge>{gaps.summary.thin_entities} thin entities</Badge>
            <Badge>{gaps.summary.single_source_topics} single-source topics</Badge>
            <Badge>
              {gaps.never_retrieved.count}/{gaps.never_retrieved.of_chunks} chunks never retrieved
            </Badge>
          </div>
          {gaps.unanswered_questions.length > 0 && (
            <>
              <h4>Questions the KB could not answer (abstentions)</h4>
              <ul>
                {gaps.unanswered_questions.map((q: any, i: number) => (
                  <li key={i}>
                    {q.question}{" "}
                    <span className="muted small">
                      ({q.kind} · {q.created_at ? new Date(q.created_at).toLocaleString() : ""})
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
          {gaps.failed_documents.length > 0 && (
            <>
              <h4>Failed documents</h4>
              <ul>
                {gaps.failed_documents.map((d: any, i: number) => (
                  <li key={i}>
                    {d.filename} — <span className="muted small">{d.error || "no error recorded"}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          {gaps.thin_entities.length > 0 && (
            <>
              <h4>Thinly sourced entities</h4>
              <ul>
                {gaps.thin_entities.map((e: any, i: number) => (
                  <li key={i}>
                    {e.name} <span className="muted small">({e.type} · {e.relationships} relationships · {e.documents} documents)</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          {gaps.single_source_topics.length > 0 && (
            <>
              <h4>Topics resting on a single document</h4>
              <ul>
                {gaps.single_source_topics.map((t: any, i: number) => (
                  <li key={i}>
                    {t.label} — <span className="muted small">{t.document} ({t.chunk_count} chunks)</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          {gaps.never_retrieved.sample.length > 0 && (
            <>
              <h4>Sample of never-retrieved chunks</h4>
              {gaps.never_retrieved.sample.map((c: any, i: number) => (
                <p key={i} className="small">
                  <span className="mono muted">
                    [{c.chunk_id}] {c.filename}
                    {c.page ? ` · page ${c.page}` : ""}
                  </span>
                  <br />
                  {c.excerpt}…
                </p>
              ))}
            </>
          )}
        </section>
      )}

      {timeline && (
        <section className="card">
          <h3>Temporal coverage</h3>
          <p className="muted small">
            {timeline.method} {timeline.undated_chunks} of {timeline.chunks_considered} chunks
            carried no year.
          </p>
          {timeline.timeline.length === 0 ? (
            <EmptyState
              title="No years found"
              hint="No metadata years or in-text years were detected in this knowledge base."
            />
          ) : (
            <>
              <div className="stack" style={{ gap: 4 }}>
                {timeline.timeline.map((row: any) => (
                  <div key={row.year} className="row-wrap" style={{ alignItems: "center" }}>
                    <span className="mono small" style={{ width: 52 }}>
                      {row.year}
                    </span>
                    <div
                      style={{
                        height: 12,
                        width: `${Math.max(3, (row.chunks / timelineMax) * 320)}px`,
                        background: "var(--accent, #2563eb)",
                        borderRadius: 3,
                      }}
                    />
                    <span className="muted small">
                      {row.chunks} chunks · {row.documents} documents
                    </span>
                  </div>
                ))}
              </div>
              {timeline.coverage_gaps.length > 0 && (
                <p className="small" style={{ marginTop: 10 }}>
                  <strong>Coverage gaps:</strong>{" "}
                  {timeline.coverage_gaps
                    .map((g: any) => `${g.from_year}–${g.to_year}`)
                    .join(", ")}
                </p>
              )}
            </>
          )}
        </section>
      )}

      <section className="card">
        <h3>
          <Play size={16} /> Research brief
        </h3>
        <p className="muted small">
          Generates a citation-grounded brief for a research question over the selected
          knowledge base (bounded agent: plan → retrieve → synthesise), with the deterministic
          evidence map over the retrieved passages.
        </p>
        <form onSubmit={generateBrief}>
          <Field label="Research question">
            <textarea
              required
              rows={3}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="e.g. What does the evidence say about the effectiveness of Treatment X, and where do sources disagree?"
            />
          </Field>
          <button className="btn btn-primary" type="submit" disabled={!kbId || busy !== ""}>
            <Play size={15} /> {busy === "brief" ? "Generating…" : "Generate research brief"}
          </button>
        </form>
        {brief && (
          <div className="stack" style={{ gap: 10, marginTop: 12 }}>
            <div className="row-wrap">
              {brief.insufficient_evidence ? (
                <Badge tone="warning">insufficient evidence in this KB</Badge>
              ) : (
                <Badge tone="success">evidence-backed</Badge>
              )}
              <Badge>{brief.passages} passages</Badge>
              <Badge>{brief.evidence_map.stats.contradictions} contradicting pairs</Badge>
              {brief.trace_id && (
                <span className="muted small mono">trace {brief.trace_id.slice(0, 8)}…</span>
              )}
              {brief.model && <span className="muted small">{brief.model}</span>}
            </div>
            {brief.sources.length > 0 && (
              <p className="small">
                <strong>Sources:</strong> {brief.sources.join(", ")}
              </p>
            )}
            <Markdown text={brief.brief || "(no brief produced)"} />
            <p className="muted small">{brief.method}</p>
          </div>
        )}
      </section>
    </div>
  );
}
