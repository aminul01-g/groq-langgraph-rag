# Security — RAG Studio

This document describes controls actually implemented in this codebase and
their limits. It is **not** a security certification and claims none.

## Credentials & secrets

- Provider API keys are encrypted at rest with AES-256-GCM
  (`APP_ENCRYPTION_KEY`, 32 bytes, base64, env-only). Plaintext keys are
  accepted on write, never returned by any API response (only `api_key_set`),
  redacted from error messages and logs.
- In `APP_ENV=production`, startup **fails closed** without `JWT_SECRET` and a
  valid 32-byte `APP_ENCRYPTION_KEY`. Development falls back to clearly-marked
  dev secrets — never use those defaults beyond local machines.
- Platform API keys are shown once at creation; only SHA-256 hash + prefix are
  stored. Key rotation = delete + re-create (revocation is immediate).
- `.env` is gitignored; `.env.example` contains placeholders only. Never commit
  a real `.env`, and rotate any provider key that has been shared in plain text
  (chat transcripts, tickets) — treat shared keys as exposed.

## Authentication & sessions

- Passwords: Argon2id (argon2-cffi, current defaults). Login errors are generic.
- Access tokens: HS256 JWTs, 30-minute TTL, carrying user + session id.
- Refresh tokens: opaque, 7-day, stored hashed in revocable session rows,
  delivered as httpOnly cookies, rotated on every use. The frontend
  transparently refreshes on 401 (shared in-flight, one retry); the backend
  accepts a just-rotated token for 60s to cover multi-tab rotation races.
- Logout and password reset revoke live sessions. Password-reset tokens are
  hashed, single-use, 1-hour expiry; the API echoes the token only outside
  production (deployments deliver via their mail channel).

## Authorization & tenancy

- Every protected route resolves the principal (JWT or scoped API key) and
  requires a workspace membership role (viewer < member < admin < owner).
- Cross-workspace access returns **404**, not 403 — existence is not leaked.
- API keys are bound to one workspace and scoped read/write/admin; JWT users
  act only where they are members.
- Vector search is structurally scoped by `(workspace_id, kb_id)` in every
  adapter; chunk rows carry both ids and queries filter on them.

## Input handling

- Uploads: size cap (`MAX_UPLOAD_BYTES`), magic-byte MIME sniffing
  (extensions never trusted), empty-file rejection.
- ZIP archives: entry-count and expanded-size caps, absolute/`..` path
  rejection (zip-slip), no nested archives.
- URL ingestion: http/https only, per-redirect re-validation, DNS results
  checked against private/loopback/link-local/reserved/multicast ranges
  (SSRF guard; `ALLOW_PRIVATE_URLS=true` exists for trusted local dev only).
- Stored files use server-generated, workspace/KB-scoped paths — user
  filenames never become filesystem paths.
- All request/response contracts are pydantic-validated; uploads and JSON
  imports surface per-row errors instead of partial silent corruption.

## Prompt-injection posture

Uploaded documents and retrieved passages are **untrusted data**:
- Evidence is framed inside a fixed system prompt ("answer using ONLY the
  evidence; cite or abstain") — retrieved text cannot become instructions.
- Agent tools are an allowlist (KB retrieval, synthesis, evidence map) with
  step/time bounds; document content cannot grant tools or widen KB access,
  and there is no code-execution tool.
- Grounded mode fails closed: uncited/unvalidated sentences are dropped or
  the answer abstains, so injected passages still must pass citation
  containment against chunks that were actually retrieved for the query.

## Platform controls

- CORS allowlist from env (`CORS_ORIGINS`), credentials-aware for the SPA.
- Per-IP sliding-window rate limiting on `/api/*` (in-process; move to
  Redis/gateway when scaling horizontally — documented limit).
- Request IDs on every response; structured JSON logs that exclude question
  text and secrets; provider errors normalised + redacted (status surfaced
  as 502 with a safe message, never stack traces or upstream bodies verbatim
  beyond a truncated, redacted excerpt).
- Webhook deliveries are HMAC-SHA256 signed when a secret is configured;
  secrets encrypted like provider keys.
- Audit log records security-relevant actions (auth, provider/model changes,
  uploads, deletions, key management, agent runs) per workspace.

## Known limitations

- Dev-mode secret fallbacks exist for local convenience — production must set
  real `JWT_SECRET`/`APP_ENCRYPTION_KEY` (enforced) and should use a secret
  manager, TLS termination, and a reverse proxy.
- Rate limiting is per-process memory; multi-instance deployments need a
  shared store.
- Refresh-token grace window (60s) intentionally trades a small replay window
  for multi-tab usability; shorten/disable if your threat model requires it.
- No dependency auto-update bot configured; run `pip-audit`/`npm audit` in CI
  if you fork this for production (`npm audit` on `apps/web` currently clean).
- CSRF: bearer-token auth + SameSite=Lax refresh cookies keep the cookie
  surface minimal (refresh cookie is httpOnly and path-scoped to `/auth`);
  API-key clients are not cookie-based.
