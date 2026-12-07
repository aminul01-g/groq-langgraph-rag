# Bugs & Fixes — found by using the product, fixed in-process

Format: symptom → root cause → fix (file) → regression test → live retest.

## This mission (Knowledge Intelligence)

### B-101 · KB-wide contradiction scan reports URL fragments as contradictions
- **Symptom**: scanning the résumé KB listed "contradictions" between lines
  like `github.com/aminul01-g/sdp400-CareerLens_AI` — numbers (1.0, 400.0)
  parsed from URL text.
- **Root cause**: the frozen evidence map was designed for query-retrieved
  passages; applied KB-wide, line-fragment claims (URLs, headings) pass the
  ≥4-token claim floor and their embedded digits read as conflicting numbers.
- **Fix**: platform-side surfacing policy in `src/rag_studio/insights.py` —
  `_claim_is_substantive()` (≥4 alphabetic tokens, ≥50% of tokens) filters
  fragment claims; contradictions require Jaccard ≥0.35 (frozen floor 0.20);
  stats now report filtered counts (`fragment_claims_filtered`). Frozen core
  untouched.
- **Regression**: `test_insights_contradictions_topics_timeline_and_gaps`
  plants a links.txt of URL lines; asserts no URL claim is reported and
  reported count equals filtered stats.
- **Retest**: live rescan of résumé KB clean of URL noise; planted
  12%-vs-41% pair still detected (Jaccard 0.88). ✅

### B-102 · Borderline pair at minimum overlap (product-name numbers)
- **Symptom**: after B-101, one pair remained: "…YOLOv8…" vs "…aminul01…"
  numbers 8.0 vs 1.0 at Jaccard 0.20.
- **Root cause**: minimum overlap floor too permissive for KB-wide scans.
- **Fix**: surfacing floor raised to Jaccard ≥0.35 in `contradiction_scan`;
  method string documents it.
- **Regression**: same insights test (trial pair at 0.88 still reported).
- **Retest**: live scan clean; planted pair detected. ✅

### B-103 · Topic label leads with a pure number ("800 · admissions · …")
- **Symptom**: TF-IDF head term for the trial topic was the sample size.
- **Root cause**: `_topic_terms` included digit tokens; rare-number terms
  score high on IDF.
- **Fix**: exclude `tok.isdigit()` terms in `insights._topic_terms`.
- **Regression**: existing insights test asserts non-empty terms per topic.
- **Retest**: live topics re-run after backend restart. ✅

### B-104 · Frontend build: lucide icon `Timeline` does not exist in pinned version
- **Symptom**: `tsc` error TS2305 on the new page.
- **Fix**: swapped to `CalendarRange` in `Insights.tsx`; production build
  passes (JS 289.9 kB / gzip 82.1 kB). Dev-time catch, never shipped. ✅

## Previous mission (live Groq journey) — still in effect

### B-001 · No-workspace dead-end loop
Every page (incl. Settings) rendered "No workspace yet", so no workspace
could ever be created. **Fix**: first-run onboarding screen in `App.tsx`
(commit `e41d408`); verified by creating the owner's workspace live.

### B-002 · Groq `【chunkid】` citations rejected by validator
Model emitted fullwidth brackets; containment validation dropped all
sentences. **Fix**: bracket normalisation in `retrieval.py` +
regression test (`f4a67b4`).

### B-003 · Access-token expiry dead-end (401 storm)
30-min JWT expiry left the SPA unusable. **Fix**: transparent refresh-cookie
flow in `apps/web/src/api.ts` + 60-second backend rotation grace for
multi-tab races; covered by refresh-grace test.

### B-004 · Agents displayed raw `INSUFFICIENT_EVIDENCE`
**Fix**: plain-language abstention + extractive fallback for summary-style
tasks in `agents.py`.

### B-005 · Stale evaluation detail after refresh; misleading citation badge;
Groq embeddings capability + ASR/TTS model misclassification; graph fragment
entities; responsive table/graph squeeze — each fixed in `f4a67b4` /
`6ed8643` / `5513324` with live browser re-verification and screenshots.

## Defect policy going forward

Anything found during live use gets: reproduction here, root-cause fix in
the owning layer (platform policy vs frozen core kept distinct), a
regression test, and a live retest of the same workflow before handover.
