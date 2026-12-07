# Technical Debt — known, owned, and scheduled

## Carried from before this mission (unchanged, documented honestly)

1. **mypy strict `type-arg` warnings (4)** on bare `dict` return annotations in
   `src/grounded/evidence.py` `to_dict` methods. Cosmetic; fix opportunistically
   with `dict[str, Any]` when that file is next touched for its owner's work.
2. **Owner's uncommitted changes** to `src/grounded/evidence.py` and
   `tests/test_evidence.py` exist in the working tree (pre-existing, preserved
   untouched through both missions; owner to commit separately). One
   ruff-format nit lives in that uncommitted test file.
3. **Legacy demo (`backend/`, Streamlit)** is frozen in place; it shares no
   code with the platform. Deleting it is a product decision, not scheduled.
4. **In-process rate limiting** (`RateLimiter` in `main.py`) is per-process
   memory; multi-instance deployments need Redis/gateway limiting.
5. **Refresh-token 60s grace window** trades a small replay window for
   multi-tab usability; documented in `docs/SECURITY.md`.
6. **Docker live verification gap**: pgvector/Qdrant live-server paths are
   implemented and contract-tested but image builds + live runs await a
   Docker daemon (unavailable in the dev environment).

## Debt discovered/created knowingly in this mission

7. **Insights caps are explicit, not silent**: contradiction scan ≤400 chunks
   / 300 claims, topics ≤800 chunks, timeline ≤5000 chunks; responses carry
   `truncated` flags. Larger KBs need sampled or incremental analysis —
   scheduled only if real KB sizes demand it (measure first).
8. **Topic clustering is greedy leader clustering** (single representative
   vector per cluster), chosen for determinism and explainability over
   k-means elegance. Centroid refinement is a measured-experiment candidate,
   not a drive-by change.
9. **Retrieval confidence is a labelled heuristic**, not a calibrated
   probability (calibration study = idea I-28, evidence-gated).
10. **No Playwright E2E in CI yet**: browser journeys are performed live by
    the agent (documented in USER_SIMULATION_AND_UX_TESTING.md) but not
    codified as CI tests. Adding them is the top testing follow-up.
11. **Frontend `any` types** pervade page components (pre-existing style);
    API contracts are runtime-validated server-side. Tightening is gradual.
12. **Contradiction scan is O(claims²)** via the frozen pairwise comparator,
    bounded by the 300-claim cap (≈45k comparisons worst case, milliseconds
    locally). KBs beyond the cap get partial coverage, flagged in-response.

## Explicitly not debt (deliberate decisions)

- Ordered component rows instead of a free-form node canvas: every rendered
  component executes server-side; decorative canvases were rejected.
- SQLite default for local dev: zero-config onboarding; Postgres via Docker
  for deployment. Two supported paths, both migrated-tested.
- No broker (Celery/Redis queue): DB-backed jobs + worker keep the
  single-node install to one command while the queue shape stays swappable.
