# Deployment — RAG Studio

## Option A: local development (no Docker, SQLite)

```bash
pip install -e ".[platform,dev]"                      # or uv pip install -e ".[platform,dev]"
export JWT_SECRET=dev-secret                          # any string locally
export APP_ENCRYPTION_KEY=$(python -c "from rag_studio.config import generate_encryption_key; print(generate_encryption_key())")
rag-studio                                            # API on :8000, docs at /docs
rag-studio-worker                                     # optional; API also runs jobs in-process
cd apps/web && npm install && npm run dev             # UI on :5173 (proxies /api to :8000)
```

Defaults: `DATABASE_URL=sqlite:///./data/rag_studio.db` (tables auto-created on
first boot; for managed upgrades use Alembic, below), uploads under
`data/rag_studio/`. Register → create a workspace (mock provider seeded) →
you're running with zero external keys.

If port 8000 is taken (e.g. by the legacy `grounded-serve` demo), run the API
on another port (`uvicorn rag_studio.main:app --port 8001`) and point the dev
proxy at it: `VITE_API_PROXY_TARGET=http://localhost:8001 npm run dev`.

## Option B: Docker Compose (PostgreSQL + pgvector)

```bash
JWT_SECRET=change-me-to-a-long-random-string \
APP_ENCRYPTION_KEY=$(python -c "from rag_studio.config import generate_encryption_key; print(generate_encryption_key())") \
  docker compose -f docker-compose.platform.yml up -d --build
# Web UI http://localhost:8080 · API http://localhost:8000/docs
docker compose -f docker-compose.platform.yml ps
docker compose -f docker-compose.platform.yml logs -f api worker
docker compose -f docker-compose.platform.yml down            # keep volumes
docker compose -f docker-compose.platform.yml down -v         # wipe postgres+uploads
```

Services: `postgres` (`pgvector/pgvector:pg16`, host port 127.0.0.1:54329),
`api` (`Dockerfile.platform`, 127.0.0.1:8000, healthcheck on `/healthz`),
`worker` (same image, `python -m rag_studio.worker`), `web`
(`Dockerfile.web`, nginx serving the built SPA and proxying `/api` to the
api service, host port 8080). Optional Qdrant: add `--profile qdrant`
(port 6333) and set a knowledge base's vector store to `qdrant` with base URL
`http://qdrant:6333`.

The legacy stack remains available separately via the original
`docker-compose.yml` (Streamlit + Groq/Pinecone backend, needs its own keys).

## Option C: cost-free hosting

### C1. Render free tier (one-click blueprint, demo-grade)

`render.yaml` deploys a single Docker web service (`Dockerfile.free`):
the API serves the built SPA itself (`RAG_STUDIO_STATIC_DIR`), SQLite +
`local_exact` vectors, ingestion jobs in-process — no worker/Postgres
needed. One click (branch must match `branch:` in `render.yaml`):

```
https://render.com/deploy?repo=https://github.com/aminul01-g/groq-langgraph-rag&branch=mission/transformation
```

At the prompt, set **APP_ENCRYPTION_KEY** (generate with
`python -c "from rag_studio.config import generate_encryption_key; print(generate_encryption_key())"`;
Render auto-generates `JWT_SECRET`). After merging
`mission/transformation` into `main`, delete the `branch:` line in
`render.yaml` so deploys track `main`.

Free-tier realities — read before relying on it:

- The service **spins down when idle** (first hit after idle is slow) and
  has a monthly free-hours budget.
- The filesystem is **ephemeral**: SQLite data and uploads reset on
  restart/redeploy. Perfect for a public demo; not for data you care about.
- Memory is small (512 MB class): the image omits `faiss-cpu`, `psycopg`,
  `fastembed`, and `langgraph`; those features degrade gracefully
  (explicit errors / deterministic fallbacks). Mock provider is seeded per
  workspace, so the full flow works with zero keys; add your own provider
  keys in the UI for real answers.
- The combined serving mode was smoke-tested locally (production env,
  fresh DB: SPA index, `/healthz`, register → workspace → KB → ask) and is
  covered by `test_single_container_static_serving`; the Docker image
  build itself was not run in the dev environment (no daemon there).

### C2. Oracle Cloud Always Free (persistent, genuinely free VM)

Create an Always Free ARM instance (Ampere A1, up to 4 OCPU / 24 GB RAM),
open ports 8080/8000 in its security list + `ufw`, then run Option B
verbatim:

```bash
git clone https://github.com/aminul01-g/groq-langgraph-rag
git checkout mission/transformation   # until merged to main
JWT_SECRET=... APP_ENCRYPTION_KEY=... \
  docker compose -f docker-compose.platform.yml up -d --build
```

This is the recommended zero-cost \emph{persistent} deployment: full
Postgres+pgvector stack, data survives restarts, only your own electricity
of attention is spent. Put it behind your domain with any reverse proxy +
TLS when ready.

### C3. Hugging Face Spaces (free CPU, Docker space)

Viable with the same `Dockerfile.free` as a Docker Space (single container;
set `APP_PORT`/Space port 7860 via the `PORT` env the image already
honours). Same ephemeral-filesystem caveat as C1.

## Migrations

```bash
DATABASE_URL=postgresql+psycopg://rag:password@localhost:54329/rag_studio alembic upgrade head
DATABASE_URL=sqlite:///./data/rag_studio.db alembic upgrade head   # equivalent for local dev
alembic downgrade <revision>                                      # tested up/down/up on SQLite
```

Note: app boot also calls `create_all` for the configured DB when tables are
absent (local convenience); Alembic is the managed path for upgrades on an
existing database — don't mix the two on the same DB expecting history.

## Environment reference

See `.env.example` (platform section). Production essentials:

| Variable | Production guidance |
|---|---|
| `APP_ENV=production` | Startup **fails** without `JWT_SECRET` + valid `APP_ENCRYPTION_KEY` |
| `JWT_SECRET` | ≥48 random chars (`secrets.token_urlsafe(48)`) |
| `APP_ENCRYPTION_KEY` | Fresh `generate_encryption_key()` output; back it up — losing it makes stored provider keys undecryptable (users must re-enter them) |
| `DATABASE_URL` | `postgresql+psycopg://…` with backups; SQLite only for single-node dev |
| `CORS_ORIGINS` | Exact UI origins (the compose default includes localhost:8080/5173 — tighten for real domains) |
| `ALLOW_PRIVATE_URLS` | Keep `false` (SSRF guard for URL ingestion) |
| `RAG_STUDIO_DATA_DIR` | Persistent volume (uploads); back up with the DB |
| `RAG_STUDIO_STATIC_DIR` | Single-container mode only: built SPA directory (`/app/static` in `Dockerfile.free`); API then serves UI + `/api` same-origin |

## Production checklist

- [ ] `APP_ENV=production` + real secrets via a secret manager (never committed)
- [ ] TLS termination (reverse proxy / platform TLS) — cookies/JWTs assume it
- [ ] `CORS_ORIGINS` restricted to your actual UI origin(s)
- [ ] Postgres with automated backups + volume snapshots for uploads
- [ ] `alembic upgrade head` in the deploy pipeline before starting the new API
- [ ] Worker running (`rag-studio-worker`) if you disable in-process jobs at scale
- [ ] Health probes: `/healthz` (liveness), `/readyz` (DB), alerts on `/metrics`
- [ ] Rotate any provider key that was ever shared in plain text (chat/tickets)
- [ ] Rate limiting is per-process — put the API behind a gateway/Redis limiter
      if you scale beyond one instance

## Troubleshooting

- **`address already in use` (8000)**: another service (often the legacy
  `grounded-serve`) owns it. Run the Studio API on a free port + set
  `VITE_API_PROXY_TARGET` accordingly (local) — inside Compose, the api
  container's internal port doesn't clash, only the host binding does.
- **Docker daemon unavailable**: `docker info` fails with no socket — start
  Docker Desktop/your daemon, or use the local (non-Docker) path above.
- **401 loop after ~30 min**: fixed — the SPA now transparently refreshes via
  the httpOnly cookie. If you see a login screen once after upgrading, log in
  once (old pre-fix tabs can't refresh).
- **Provider test fails**: check the normalised error on the provider card;
  verify base URL (custom endpoints need the `/v1` suffix the vendor expects)
  and that the key has model-list/chat permissions. Groq has no embeddings
  endpoint — use a localfastembed/OpenAI-compatible embedding provider.
- **Ingestion failed with “no extractable text”**: scanned/image PDFs need OCR
  (not bundled) — OCR the file externally or upload the text layer version.
- **DB undecryptable provider keys after key change**: `APP_ENCRYPTION_KEY`
  changed vs. the one used at storage time — restore the original key or have
  users re-enter provider keys (by design, keys cannot be recovered).
