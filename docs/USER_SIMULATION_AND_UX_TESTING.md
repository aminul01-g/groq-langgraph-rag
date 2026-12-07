# User Simulation & UX Testing — acting as a real user in the browser

Method: the running app (frontend :5173, API :8001) was driven in a real
Chromium session via browser automation — visible clicks, form fills,
file uploads — across four personas. Defects found were fixed in-process,
regression-tested, and the failing workflow re-run live. Full defect
register: `BUGS_AND_FIXES.md`.

## This mission's session (2026-12-07, Knowledge Intelligence focus)

Environment: owner's signed-in browser profile, "Aminul Workspace"
(providers: Groq live + local fastembed + mock; existing KBs: résumé,
Groq Live KB).

### Persona 1 — Beginner (first-run clarity)
1. Landed on Overview already signed in; sidebar now includes
   **Knowledge Intelligence** between Knowledge Graph and Traces
   (navigation reflects implemented capability only). ✅
2. Opened Knowledge Intelligence: KB selector + four plainly-labelled
   analysis buttons + research-brief form render with no dead controls. ✅

### Persona 2 — Researcher (contradiction + brief workflow)
3. Ran **Scan for contradictions** on the résumé KB → surfaced URL-fragment
   false positives (numbers parsed from `sdp400` URLs). **Defect found
   live** → fixed (substantive-claim filter + Jaccard ≥0.35 surfacing
   floor), regression test added, backend restarted, scan re-run clean. ✅
4. Created **Innovation Lab KB** through the UI form (name, embedding
   model, vector store, chunking controls all functional). ✅
5. Uploaded three documents through the dropzone: two near-identical trial
   reports (12% vs 41% admission reduction) and a 2020/2023 garden timeline
   doc. All reached **ready** with chunks; vector count 3. ✅
6. Knowledge Intelligence on the new KB:
   - Contradictions: exactly **1 pair** (trial-a vs trial-b, Jaccard 0.88),
     both passages shown with filenames and `[chunkid]` citations. ✅
   - Topics: trial chunks grouped (embedding clustering), garden chunk
     singleton; label initially led with numeric term "800" — cosmetic
     defect fixed (pure-numeric terms excluded from TF-IDF labels). ✅
   - Gaps: 3/3 chunks never retrieved (correct — nothing asked yet). ✅
   - Timeline: 2020 (3 chunks), 2023 (1 chunk), gap **2021–2022** named. ✅
7. **Research brief** ("what do sources say/disagree on Treatment X?") with
   the real Groq model: structured cited report, evidence-backed badge,
   3 passages, disagreement section quoting both figures with citations,
   trace id recorded. ✅

### Persona 3 — AI/ML engineer (gaps loop + inspection)
8. Chat Workspace on the same KB: asked "What is the population of the
   Mars colonies?" → grounded **abstention** ("couldn't find sufficient
   evidence"), no-citations badge, sources panel showing weak scores
   (0.016) for orientation. ✅
9. Back in Knowledge Gaps: the Mars question now listed under unanswered
   questions with timestamp; never-retrieved dropped to 0/3 after chat +
   brief traces retrieved all chunks. The analysis reflects real usage. ✅

### Persona 4 — Advanced developer (cross-checks)
10. Verified no console/page errors during the session (browser aftermath
    reported 0 errors across steps); API timings for insights endpoints on
    a small KB measured 3–10 ms locally (see PERFORMANCE_AND_RELIABILITY).
11. Screenshot captured: `docs/screenshots/knowledge-intelligence.png`
    (contradictions + gaps sections, KB selector, action buttons).

## Previous mission's live journeys (summary, same method)

- Register → onboarding (no-workspace loop found & fixed) → workspace with
  seeded mock provider → Groq provider added in UI (key encrypted, never
  rendered) → model discovery (11 models) → default chat + fastembed
  embeddings → KB upload/ingestion → chunk inspection → Groq chat with
  validated citations → pipeline execution → trace inspection → evaluation
  experiment → LangGraph agent run → knowledge-graph LLM extraction →
  API key + usage + settings. Responsive review at multiple widths found
  and fixed table squeeze, graph legibility, topbar wrap (commit
  `6ed8643`); token-expiry dead-end, `【chunkid】` citation rejection and
  raw `INSUFFICIENT_EVIDENCE` agent output were found live and fixed
  (`f4a67b4`). Screenshots: `docs/screenshots/{overview,chat-groq,knowledge-graph}.png`.

## Known remaining UX limits (honest)

- Topic labels are TF-IDF head terms — useful, sometimes terse.
- Contradiction results are triage: users must read both cited passages
  (by design; the UI shows them side by side).
- No scheduled digests or export of insight reports yet (I-33 deferred);
  briefs can be copied from the page / via trace records.
- Playwright E2E in CI is not yet codified (agent-driven live testing is
  documented here instead) — top testing follow-up.
