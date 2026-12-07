# RAG Studio API guide

Base path: `/api/v1`. Interactive OpenAPI: `/docs`. The web UI uses exactly
these endpoints — there is no frontend-only business logic.

## Authentication

- `POST /auth/register` `{name,email,password}` → `{access_token, refresh_token, user}` (refresh token also set as httpOnly cookie)
- `POST /auth/login`, `POST /auth/refresh` (rotates), `POST /auth/logout`
- `GET/PATCH /auth/me`
- `POST /auth/password-reset/request` → always 202; `POST /auth/password-reset/confirm` `{token,new_password}`
- Or send an API key: `X-API-Key: rsk_…` or `Authorization: Bearer rsk_…` (scopes: read/write/admin)

## Workspaces

`POST/GET /workspaces`, `GET/PATCH/DELETE /workspaces/{id}`,
`GET/POST /workspaces/{id}/members`, `PATCH/DELETE /workspaces/{id}/members/{member_id}`.
Creating a workspace seeds a keyless **mock provider** (`seed_mock_provider: true`, default) so the platform works with no external keys.

## Providers & models

- `GET /providers/types` — registry with per-type capabilities and default base URLs
- `POST/GET/PATCH/DELETE /workspaces/{ws}/providers...` — keys write-only/encrypted, never returned
- `POST /workspaces/{ws}/providers/{id}/test-connection` — `{ok, detail, capabilities}`
- `GET /workspaces/{ws}/providers/{id}/discover-models`, `POST .../import-models`
- `POST/GET/PATCH/DELETE /workspaces/{ws}/models...`, `POST /workspaces/{ws}/models/{id}/set-default`
- Provider types: `mock`, `openai`, `openai_compatible`, `groq`, `openrouter`, `ollama`, `huggingface`, `custom`, `anthropic`, `gemini`, `local_fastembed`. Roles: `chat`, `embedding`, `rerank`, `vision`.

## Knowledge bases & documents

- `POST/GET/PATCH/DELETE /workspaces/{ws}/knowledge-bases...`; config carries chunking (`strategy`, sizes), embedding model, vector store (`local_exact|pgvector|qdrant|faiss`), retrieval defaults
- `GET /vector-stores`, `GET /chunking-strategies`
- `POST /workspaces/{ws}/knowledge-bases/{kb}/documents` (multipart upload; `?allow_duplicate=true` overrides the 409 duplicate guard)
- `POST .../documents/url` `{url}` — SSRF-guarded in the background job
- `GET .../documents`, `GET .../documents/{id}`, `PATCH .../metadata`, `DELETE ...`
- `POST .../documents/{id}/replace` (new version), `POST .../documents/{id}/retry`
- `GET .../documents/{id}/preview`, `GET .../documents/{id}/chunks?q=&limit=&offset=`
- `GET /workspaces/{ws}/ingestion-jobs`, `POST /workspaces/{ws}/ingestion-jobs/{id}/retry`

Example:

```bash
curl -X POST localhost:8000/api/v1/workspaces/$WS/knowledge-bases/$KB/documents \
  -H "Authorization: Bearer $TOKEN" -F file=@paper.pdf
curl localhost:8000/api/v1/workspaces/$WS/ingestion-jobs -H "Authorization: Bearer $TOKEN"
```

## Asking (REST + SSE)

- `POST /workspaces/{ws}/rag/ask` `{kb_id|kb_ids, query, model_id?, pipeline_id?, config?}` →
  `{answer, abstained, grounded, citations[], hits[], trace_id, model, timings_ms, stages[]}`
- Config: `strategy` (dense|bm25|hybrid), `top_k`, `candidates`, `similarity_threshold`, `rewrite_query`, `multi_query`, `rerank`, `compress_context`, `parent_child`, `grounded_mode` (strict|assisted|general), `doc_ids`, `metadata_filters`, `max_context_chars`
- Conversations: `POST/GET/DELETE /workspaces/{ws}/conversations...`,
  `POST .../messages`, `POST .../messages/stream` (SSE events: `hits`, `token`, `final`, `done`),
  `POST .../messages/{id}/regenerate`, `GET .../export?format=markdown|json`

```bash
curl -X POST localhost:8000/api/v1/workspaces/$WS/rag/ask \
  -H "X-API-Key: rsk_..." -H "Content-Type: application/json" \
  -d "{\"kb_id\": \"$KB\", \"query\": \"What does the evidence say about X?\"}"
```

## Pipelines & traces

- `GET /workspaces/{ws}/pipeline-templates`
- `POST/GET/DELETE /workspaces/{ws}/rag-pipelines...`, `POST .../{id}/versions`, `POST .../{id}/duplicate`
- `POST /workspaces/{ws}/rag-pipelines/{id}/execute` `{query, kb_id?, model_id?}`
- `GET /workspaces/{ws}/traces?kind=&kb_id=&q=`, `GET /workspaces/{ws}/traces/{id}` — rewritten query, hits+scores, context, stages, timings, tokens

## Evaluation laboratory

- Datasets/cases: `POST/GET/DELETE /workspaces/{ws}/evaluation-datasets...`, `POST .../cases`, `POST .../cases/bulk`, `POST .../cases/import-jsonl` (multipart)
- Experiments: `POST /workspaces/{ws}/evaluation-experiments` `{name, kb_id, config:{dataset_id, judge_model_id?}}` → runs as a background job
- `POST /workspaces/{ws}/evaluation-experiments/baseline/scifact/import` — frozen measured baseline (read-only)
- `GET /workspaces/{ws}/evaluation-experiments/compare?ids=a,b`, `GET .../{id}/export?format=json|csv`
- Measured metrics are computed directly (Recall@5, Precision@5, MRR@5, nDCG@5, token-F1, citation support, latency, tokens, cost, bootstrap CI). Optional judge scores are keys like `faithfulness_llm_judged` and are labelled as judge outputs, never as measurements.

## Agents & knowledge graph

- `POST /workspaces/{ws}/agents/run` `{task_type: research|summarize|compare|extract|contradiction|report, prompt, kb_ids[], model_id?, max_steps?}`
- `GET /workspaces/{ws}/knowledge-bases/{kb}/graph`, `POST .../graph/extract?model_id=`
- `GET /workspaces/{ws}/graph/sources/{chunk_id}` — passage behind a relationship

## Platform

- API keys: `POST/GET/DELETE /workspaces/{ws}/api-keys` (plaintext returned once at creation)
- Webhooks: `POST/GET/DELETE /workspaces/{ws}/webhooks`, `POST .../{id}/test`, `GET .../{id}/deliveries` — events emitted: `ingestion.completed/failed`, `graph_extract.completed/failed`, `evaluation.completed/failed` (subscribe with `"*"` for all)
- `GET /workspaces/{ws}/usage`, `GET /workspaces/{ws}/audit-logs`, `POST /workspaces/{ws}/export`
- Ops: `GET /healthz`, `GET /readyz`, `GET /metrics` (Prometheus text)

Common errors: `401` unauthenticated, `403` insufficient role/scope, `404` not found **or not in your workspace** (existence is not leaked), `409` duplicate/conflict, `429` rate limited, `502` upstream provider failure (normalised, secrets redacted).
