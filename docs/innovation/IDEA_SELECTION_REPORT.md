# Idea Selection Report — Groq LangGraph RAG

## Scoring method

Seven criteria, 0–10 each, weighted exactly as specified by the mission:

`score = 0.20·UV + 0.20·MD + 0.15·TF + 0.15·AID + 0.15·PU + 0.10·LTP + 0.05·COS`

UV user value · MD market differentiation · TF technical feasibility ·
AID AI/ML engineering depth · PU practical usefulness · LTP long-term potential ·
COS cost and operational sustainability.

Scores were assigned before the implementation decision and are not adjusted to fit it.
Ties are broken by innovation diversity and dependency synergy, documented per row.

## Scores

| # | Idea | UV | MD | TF | AID | PU | LTP | COS | Weighted |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A01 | Evidence Map & Contradiction Detection | 9 | 8 | 9 | 8 | 9 | 9 | 9 | **8.65** |
| A03 | Citation Verification Studio | 8 | 8 | 8 | 7 | 8 | 8 | 8 | **7.85** |
| A12 | Knowledge Briefing Generator | 8 | 8 | 7 | 7 | 8 | 7 | 7 | **7.55** |
| A13 | Contradiction Timeline | 7 | 8 | 7 | 7 | 7 | 7 | 8 | **7.25** |
| A07 | Self-Evaluating Retrieval | 7 | 7 | 7 | 8 | 7 | 8 | 7 | **7.25** |
| A04 | Knowledge Graph Explorer | 7 | 8 | 6 | 8 | 7 | 8 | 6 | **7.25** |
| A02 | Temporal Knowledge Retrieval | 8 | 7 | 7 | 6 | 8 | 7 | 7 | **7.20** |
| A08 | Corpus Health Auditor | 7 | 6 | 9 | 5 | 8 | 7 | 9 | **7.05** |
| A05 | Research Notebook | 8 | 6 | 8 | 5 | 8 | 7 | 8 | **7.05** |
| A15 | Retrieval Ablation Lab | 6 | 7 | 8 | 7 | 7 | 7 | 7 | **6.95** |
| A10 | Query Decomposition | 7 | 6 | 6 | 8 | 7 | 7 | 6 | **6.75** |
| A09 | Answer Diffing | 6 | 7 | 8 | 5 | 7 | 7 | 8 | **6.70** |
| A06 | Multi-Agent Orchestrator | 6 | 6 | 5 | 8 | 6 | 7 | 5 | **6.20** |
| A14 | RAG Playground SDK | 6 | 5 | 9 | 3 | 6 | 6 | 8 | **5.90** |
| A11 | Personalized Workspace | 7 | 5 | 6 | 4 | 7 | 6 | 7 | **5.90** |

## Selected portfolio (six ideas)

### High priority
1. **A01 Evidence Map & Contradiction Detection** (8.65) — highest score; the only idea
   that changes the product's core question from "what is the answer" to "what does the
   evidence actually say", and it reuses the existing retrieval core with no new cost.
2. **A03 Citation Verification Studio** (7.85) — directly extends the repository's
   existing differentiator (citation validation) from a boolean into an inspectable
   workflow.
3. **A12 Knowledge Briefing Generator** (7.55) — highest-value synthesis artifact;
   complements A01 rather than duplicating it (orientation vs conflict inspection).

### Medium priority
4. **A13 Contradiction Timeline** (7.25) — depends on A01; adds chronology, which turns
   a conflict into an actionable question ("is this just outdated?"). Selected over
   A02 because it subsumes the minimal date extraction it needs.
5. **A07 Self-Evaluating Retrieval** (7.25) — highest AI/ML depth among the tied
   ideas and addresses a real failure mode (confident answers on unanswerable
   questions).

### Ambitious experimental
6. **A04 Knowledge Graph Explorer** (7.25) — the most research-like idea, with the
   highest long-term potential and the highest uncertainty (extraction noise, graph UX).
   Chosen over A02/A08/A05 as the experimental bet.

## Rejected and why

- **A02** (7.20) is barely below the cut and is partially absorbed by A13.
- **A08/A05** (7.05) are strong but incremental; they do not change the product's question.
- **A06** (6.20) has high AI depth but poor feasibility/cost: a multi-agent graph is
  harder to evaluate and operate than a deterministic claim map.
- **A11** (5.90) is blocked by the absence of authentication on the grounded service;
  building it would be tenancy work disguised as a feature.
- **A14** (5.90) is useful plumbing but low differentiation.

## Implementation decision

**A01 was implemented in this mission** (library `grounded/evidence.py`, CLI
`grounded evidence`, `POST /evidence`, 13 tests). The other five are designed in
`INNOVATION_ARCHITECTURE.md` and remain future work; none is claimed as implemented.
