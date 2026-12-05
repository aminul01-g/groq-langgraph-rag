# Deploying the live demo

The service honours the `PORT` env var (default 8000), ships a `Dockerfile`
(model pre-fetched at build), and exposes `/healthz` for health checks — so
any Docker-capable host works. Hugging Face Docker Spaces now require PRO
(creation returns 402 on free accounts), so the default path is Render.

## Render (free tier, recommended) — backend half

Status: **live end to end** — UI https://grounded-rag-demo.pages.dev
(Cloudflare Pages project `grounded-rag-demo`), backend
https://grounded-rag-demo.onrender.com (Render free service
`grounded-rag-demo`, corpus `/app/demo-corpus`). Verified 2026-12-05:
`/readyz` returns ready with 3 chunks; a SciFact question returns a
citation-supported answer. To change the backend URL later, re-export:

1. Create/login at render.com, connect the GitHub account.
2. **New → Web Service** (or New → Blueprint using `render.yaml` in this repo).
   - Repo: `aminul01-g/groq-langgraph-rag`, branch `flagship/grounded-rag-v1`
   - Runtime: Docker, Dockerfile at repo root
   - Health check path: `/healthz`
3. Deploy. First build takes a few minutes (deps + embedding model fetch).
4. Note the service URL Render assigns (expected
   `https://grounded-rag-demo.onrender.com`; may gain a suffix if taken).
5. Point the Pages UI at it and redeploy:

   ```bash
   python scripts/export_demo.py --api-base https://YOUR-SERVICE.onrender.com
   wrangler pages deploy demo-site --project-name grounded-rag-demo --branch main --commit-dirty=true
   ```

6. Verify: open https://grounded-rag-demo.pages.dev and ask "Which port does
   the FastAPI backend run on?"

Free-tier behaviour: the service sleeps after ~15 minutes idle and wakes on
the next request (~30–60s cold start, since the model is baked into the image
it does not re-download). CORS is enabled on the API by default.

## Hugging Face Spaces (if PRO)

The staged files used for the attempted deploy are a `Dockerfile`,
`pyproject.toml`, `src/`, `eval/corpus/`, and a README with `sdk: docker`
frontmatter. With PRO enabled, recreate the space and upload the same folder;
the app already binds `$PORT` (7860 on Spaces).

## Fly.io (alternative)

`fly launch` with the same Dockerfile; set `PORT=8080` (or let the app read
the platform-provided port), health check `/healthz`.
