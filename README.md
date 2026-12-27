#  RAG Studio — provider-agnostic AI knowledge platform

**RAG Studio** (`src/rag_studio/` + `apps/web/`) is the platform built on this repository's measured retrieval core: register, create a workspace, connect your own AI providers (OpenAI, Anthropic, Gemini, Groq, OpenRouter, Ollama, Hugging Face, custom OpenAI-compatible endpoints — keys encrypted at rest), build knowledge bases, ingest documents through background jobs (PDF/DOCX/TXT/Markdown/CSV/JSON/HTML/ZIP/URL), chat with streaming grounded answers and chunk-level citations, inspect execution traces, configure/version RAG pipelines, run measured evaluations, use LangGraph agents and a knowledge graph, and drive everything through the same documented REST API the UI uses.

A workspace created in the UI is seeded with a **keyless mock provider**, so the complete workflow (register → workspace → KB → upload → ask → cite → trace → evaluate) runs with no API keys at all. Add real provider keys whenever you're ready.

### Run RAG Studio locally (no Docker)

```bash
pip install -e ".[platform,dev]"        # or: uv pip install -e ".[platform,dev]"

# Terminal 1 — API (SQLite by default, tables auto-created; use Alembic for managed upgrades)
JWT_SECRET=dev-secret APP_ENCRYPTION_KEY=$(python -c "from rag_studio.config import generate_encryption_key; print(generate_encryption_key())") \
  rag-studio                            # http://localhost:8000  (docs: /docs)

# Terminal 2 — optional worker (the API also processes jobs in-process in local dev)
rag-studio-worker

# Terminal 3 — web UI
cd apps/web && npm install && npm run dev   # http://localhost:5173 (proxies /api to :8000)
```

Database migrations: `DATABASE_URL=… alembic upgrade head` (initial revision is checked in under `migrations/`).

### Run RAG Studio with Docker (PostgreSQL + pgvector)

```bash
JWT_SECRET=change-me \
APP_ENCRYPTION_KEY=$(python -c "from rag_studio.config import generate_encryption_key; print(generate_encryption_key())") \
  docker compose -f docker-compose.platform.yml up -d --build
# Web UI: http://localhost:8080   API: http://localhost:8000/docs
# Optional Qdrant: add --profile qdrant
docker compose -f docker-compose.platform.yml down
```

### Screenshots (live Groq session)

| Overview — real counts, checklist, recent executions | Grounded chat — Groq answer with validated citations + source panel |
|---|---|
| ![Overview](docs/screenshots/overview.png) | ![Chat with Groq](docs/screenshots/chat-groq.png) |

| Knowledge graph — extracted entities/relationships | Knowledge Intelligence — contradictions, topics, gaps, temporal coverage |
|---|---|
| ![Knowledge graph](docs/screenshots/knowledge-graph.png) | ![Knowledge Intelligence](docs/screenshots/knowledge-intelligence.png) |

### Paper

📄 [paper/rag-studio.pdf](paper/rag-studio.pdf) — *RAG Studio: A Provider-Agnostic,
Evidence-Grounded Knowledge Intelligence Platform with Measured Retrieval* (Dec 2026).
Source: [paper/rag-studio.tex](paper/rag-studio.tex) · build notes: [paper/README.md](paper/README.md)

### RAG Studio documentation

- Assessment & reuse map: [docs/PROJECT_ASSESSMENT.md](docs/PROJECT_ASSESSMENT.md)
- Roadmap: [docs/IMPLEMENTATION_ROADMAP.md](docs/IMPLEMENTATION_ROADMAP.md)
- Architecture & security: [docs/rag-studio-architecture.md](docs/rag-studio-architecture.md)
- API guide: [docs/rag-studio-api.md](docs/rag-studio-api.md) (interactive OpenAPI at `/docs`)
- Delivery report (what's done / partial / not done, with evidence): [docs/IMPLEMENTATION_REPORT.md](docs/IMPLEMENTATION_REPORT.md)
- Product strategy & technical research: [docs/PRODUCT_STRATEGY.md](docs/PRODUCT_STRATEGY.md) · [docs/TECHNICAL_RESEARCH.md](docs/TECHNICAL_RESEARCH.md)
- Architecture, security, evaluation methodology, deployment, progress: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/SECURITY.md](docs/SECURITY.md) · [docs/EVALUATION_METHODOLOGY.md](docs/EVALUATION_METHODOLOGY.md) · [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) · [docs/PROGRESS.md](docs/PROGRESS.md)
- Innovation mission (discovery → selection → implementation → live testing): [docs/INNOVATION_DISCOVERY.md](docs/INNOVATION_DISCOVERY.md) · [docs/IDEA_CATALOG.md](docs/IDEA_CATALOG.md) · [docs/IDEA_SELECTION_REPORT.md](docs/IDEA_SELECTION_REPORT.md) · [docs/MARKET_RESEARCH.md](docs/MARKET_RESEARCH.md) · [docs/COMPETITIVE_ANALYSIS.md](docs/COMPETITIVE_ANALYSIS.md) · [docs/INNOVATION_ARCHITECTURE.md](docs/INNOVATION_ARCHITECTURE.md) · [docs/ML_ENGINEERING_DECISIONS.md](docs/ML_ENGINEERING_DECISIONS.md) · [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) · [docs/EXISTING_ARCHITECTURE.md](docs/EXISTING_ARCHITECTURE.md) · [docs/TECHNICAL_DEBT.md](docs/TECHNICAL_DEBT.md) · [docs/USER_SIMULATION_AND_UX_TESTING.md](docs/USER_SIMULATION_AND_UX_TESTING.md) · [docs/BUGS_AND_FIXES.md](docs/BUGS_AND_FIXES.md) · [docs/PERFORMANCE_AND_RELIABILITY.md](docs/PERFORMANCE_AND_RELIABILITY.md) · [docs/INNOVATION_PROGRESS.md](docs/INNOVATION_PROGRESS.md)

All configuration is environment-driven — see [.env.example](.env.example) (platform section at the bottom). In production (`APP_ENV=production`) startup refuses to run without `JWT_SECRET` and a valid 32-byte `APP_ENCRYPTION_KEY`.

Tests for the platform (mock provider, no real keys needed):

```bash
python -m pytest tests/test_rag_studio_platform.py -q
```

---

## Legacy prototype (below)

The original Groq/LangGraph/Pinecone/Streamlit chatbot remains in `backend/` + `frontend/` as the historical prototype this platform grew out of. It is preserved untouched; new work happens in RAG Studio above. The measured retrieval core described next (`grounded/`) is the foundation RAG Studio reuses.

A sophisticated Retrieval-Augmented Generation (RAG) chatbot built with **LangGraph**, **Groq**, **Pinecone**, and **Streamlit**. Combines document-based knowledge retrieval with real-time web search capabilities for comprehensive answers.

## Flagship v1 — measured retrieval core (`grounded/` package)

The `grounded/` package is a new, local-first retrieval core whose central design rule is that **every number must be reproducible by a reviewer from a clean clone**. It uses local ONNX embeddings (`BAAI/bge-small-en-v1.5`) and an exact cosine index — no hosted vector database or API key needed to reproduce retrieval metrics. Chunks carry content-addressed IDs and source offsets, so citations and evaluation labels reference verifiable evidence.

Measured on the public **BEIR SciFact** benchmark (5,183 documents, 300 test queries, external qrels; dataset SHA-256 checksums recorded in `benchmarks/results/scifact-results.json`):

| Method | nDCG@10 | 95% CI | Recall@100 | MRR@10 |
|---|---:|---|---:|---:|
| BM25 | 0.6481 | [0.603, 0.694] | 0.8659 | 0.6131 |
| Dense (bge-small) | 0.7215 | [0.679, 0.765] | 0.9550 | 0.6891 |
| Hybrid (RRF) | 0.7029 | [0.658, 0.748] | 0.9650 | 0.6736 |

Honest reading: dense retrieval beats the hybrid on nDCG@10/MRR@10 within overlapping confidence intervals, while the hybrid achieves the best Recall@100. BM25 here is unstemmed, which understates lexical baselines (published BEIR BM25 ≈ 0.665). Protocol and limitations: [docs/benchmark-protocol.md](docs/benchmark-protocol.md). Prototype assessment: [docs/assessment.md](docs/assessment.md). Fusion sensitivity — rrf_k/candidate-depth sweeps, chunking and embedder ablations, held-out query-split validation, and NFCorpus + ArguAna external checks (shipped `rrf_k=60` unchanged): [benchmarks/results/fusion-sensitivity.md](benchmarks/results/fusion-sensitivity.md).

### Agentic retrieval — bounded-controller ablation (negative result, measured)

Does a multi-round retrieval controller beat the single-shot pipeline? On this corpus, **no** — and the ablation shows why rather than just reporting a null. Six deterministic arms, one variable at a time, paired bootstrap (2,000 resamples, seed 42) over the 55-question self-authored set:

| Arm | Answered (answerable) | Correct refusal (unanswerable) | Token F1 | Mean rounds |
|---|---:|---:|---:|---:|
| A. shipped (single-shot) | 40.0% | 40.0% | 0.0364 | 0 |
| B. + lexical plan (2 queries) | 40.0% | 40.0% | 0.0364 | 2.00 |
| C. + sufficiency gate | 40.0% | 40.0% | 0.0364 | 1.05 |
| D. + abstain on low coverage | 37.5% | 46.7% | 0.0337 | 1.05 |
| F. feedback plan (PRF), forced round 2 | 37.5% | 40.0% | 0.0355 | 2.00 |

Arm B doubles retrieval work and returns a **byte-identical** result (Δ F1 0.0000, CI [0, 0]): re-asking a lexically rewritten question retrieves the same chunks, so the extra round is pure latency. Feedback-driven expansion (arm F) does not rescue it (Δ F1 −0.0007, CI [−0.0021, 0.0000]). The abstain gate (arm D) shifts the operating point rather than improving quality — correct refusals +0.0182 (CI [0.0000, 0.0545]) against answered-rate −0.0182 (CI [−0.0545, 0.0000]); both intervals touch zero at n=40 answerable.

Two claims survive, and one does not: *multi-round retrieval without information gain is pure cost*; *a lexical coverage gate trades answered-rate for refusal-rate, non-significantly at this n*; **not** *agentic retrieval improves grounded QA*. Term overlap is a weak sufficiency signal (mean 0.73, min 0.20) — the same lesson the SQuAD study recorded for citation containment. Next experiment swaps the sufficiency signal for a retrieval-score margin or cross-encoder score; the controller isolates exactly that variable. Full table, mechanism checks and limitations: [benchmarks/results/agentic-ablation.md](benchmarks/results/agentic-ablation.md).

### Grounded QA — SQuAD v2 sample (seed 7, 100 answerable + 100 unanswerable)

| Generator | Retrieval R@5 | Containment | Token F1 | Citation gold acc. | Correct refusal | Over-refusal |
|---|---:|---:|---:|---:|---:|---:|
| Extractive (offline baseline) | 0.9800 | 0.8000 | 0.0509 | 0.3433 | 0.0000 | 0.0000 |
| LLM subset (20+20, exploratory) | 1.0000 | 0.8947 | 0.2072 | 0.9500 | 0.6500 | 0.0500 |

The contrast is the finding: retrieval of the gold passage is nearly perfect (0.98), yet the extractive baseline never refuses unanswerable questions and cites the gold passage only 34% of the time. Evidence *sufficiency* — not retrieval — is the binding constraint, and the LLM generator's refusal path closes most of that gap (0.65 correct refusal, 0.95 citation gold accuracy). Full results with dataset checksums: `benchmarks/results/squad-results.json`, `benchmarks/results/squad-results-llm.json`.

Reproduce:

```bash
pip install -e ".[dev,serve]"
python -m grounded.cli benchmark scifact --embedder fastembed
python -m grounded.cli benchmark squad --embedder fastembed --generator template
```

Run the service (typed `/ask` API, `/healthz` + `/readyz`, Prometheus-style
`/metrics`, rate limiting, timeouts; see [docs/serving.md](docs/serving.md)):

```bash
grounded-serve --corpus eval/corpus --port 8000   # or: docker build -t grounded-rag .
```

**Live demo:** UI https://grounded-rag-demo.pages.dev · API
https://grounded-rag-demo.onrender.com (Render free tier — first request
after idle may take ~30–60s to wake). Technical case study:
[docs/case-study.md](docs/case-study.md).

### MCP server — use this RAG from any agent

`grounded-mcp` (`src/grounded/mcp_server.py`) exposes the measured core over the
Model Context Protocol, so Claude Code / Codex / Cursor / Hermes can call it directly:

| Tool | Returns |
|---|---|
| `search_documents(query, k)` | top-k hybrid-retrieval hits with chunk id, doc id, score, preview |
| `answer_question(question, k)` | grounded answer + sentence-level validated citations, or an explicit abstention — every call writes a trace span |
| `evaluate_grounding(dataset, limit)` | runs the labelled set and returns answered/abstention/citation-support/F1/latency metrics |

Plus one resource, `corpus://documents`. Offline by default (local ONNX embedder +
extractive generator); set `GROUNDED_GENERATOR=llm` and `LLM_*` env vars for an LLM generator.

```bash
pip install -e ".[mcp]"
grounded-mcp                                   # stdio transport
python -m grounded.mcp_server --transport streamable-http --port 8765
```

Verified end-to-end with a real MCP client session over stdio (initialize → list_tools →
3/3 tools called → resource read). Registered in Hermes as `grounded-rag` (`hermes mcp test grounded-rag` → connected, 3 tools discovered).

### Observability — traces + eval dashboard

- `src/grounded/tracing.py` — one JSONL span per answer (`var/traces/traces-YYYY-MM-DD.jsonl`):
  route, abstained, latency, per-stage timings, hits, citation support, tokens, cost.
  Wired into `/ask` (set `GROUNDED_TRACE_DIR`) and the MCP server; `/v1/traces/summary` serves the aggregate.
- `scripts/run_eval.py` — in-process grounded eval (no HTTP service needed), writes `var/eval_runs/*.json`.
- `scripts/build_dashboard.py` — renders `docs/EVAL_DASHBOARD.md` + a self-contained `var/dashboard.html`.

Current measured state (2026-12-24, `fastembed` + extractive template, 55 labelled questions —
40 answerable / 15 unanswerable):

| Metric | Value |
|---|---:|
| Answered rate (answerable) | 40.0% |
| Abstention rate (unanswerable) | 40.0% |
| Citation support rate | 100.0% |
| Token F1 | 0.036 |
| Latency p50 / p95 | 5.2 / 6.2 ms |

The 40% / 40% pair is the same limitation the paper reports at SQuAD scale: retrieval is
strong, evidence sufficiency is the binding constraint. See [docs/EVAL_DASHBOARD.md](docs/EVAL_DASHBOARD.md)
for the live table.

## What this demonstrates
- Router-based orchestration: a LangGraph agent chooses between document retrieval, web search, or a direct answer.
- A documented indexing pipeline: PDF extraction, 1,000-character chunks with 200-character overlap, 384-dimensional embeddings, Pinecone storage.
- A FastAPI service and Streamlit client that expose execution traces, packaged with Docker Compose.

## Evaluation

No real-system metrics exist yet. A labelled evaluation set and harness are in place — see [docs/legacy/evaluation-harness.md](docs/legacy/evaluation-harness.md) for the full protocol, exact metric definitions, and what was actually run:

- **Dataset:** 55 hand-written questions grounded in the repo's own legacy architecture doc (`docs/legacy/streamlit-architecture.md`, corpus copy in `eval/corpus/architecture.md`; `eval/labelled_dataset.jsonl`): 40 answerable, 15 unanswerable (facts deliberately absent from the corpus, to test refusal behaviour).
- **What was run:** only the harness self-test (mock answers) and a dry run against a stopped backend. The self-test numbers in `eval/eval_results_selftest.json` (token F1 0.2392, context overlap 0.6742) describe the mock, not this system — do not quote them as performance.
- **What is still missing:** a real run, which needs Groq, Pinecone, and Tavily credentials and a running backend. Commands are in EVALUATION.md: clear the index (`DELETE /clear-knowledge-base/`), upload `eval/corpus/architecture.pdf`, then `python eval/evaluate_rag.py --base-url http://127.0.0.1:8000 --dataset eval/labelled_dataset.jsonl --out eval_results.json`.
- **Known limit:** chunk-level precision@k/recall@k cannot be measured from the current trace — it exposes only a 200-character retrieved-content summary per retrieval node, with no chunk IDs or scores.

### Experiment tracking

Every evaluation run is logged to local MLflow (see `eval/tracking.py`), one run per evaluation in the `rag-evaluation` experiment. No hosted server or cloud account is involved: runs are stored in `mlruns/` at the repo root, which is gitignored. View them with:

```bash
pip install -r requirements.txt   # includes mlflow
mlflow ui
```

Each run records the model (`openai/gpt-oss-120b`), embedding model (`all-MiniLM-L6-v2`), Pinecone index (`rag-index`), dataset size/split and content-hash version, retrieval settings, and git commit, plus the metrics (token F1, context overlap, judge sufficiency rate, abstention-marker rate, latency p50/p95, per-route counts) and the full results JSON and per-question results as artifacts. Every run is tagged `mock` or `real` — **only runs tagged `real` count as system measurements**. A `mock` run is a harness self-test and must never be quoted as performance. Pass `--no-tracking` to `eval/evaluate_rag.py` to skip logging for a run.

Note: MLflow 3.x keeps the filesystem tracking backend in maintenance mode and refuses it unless `MLFLOW_ALLOW_FILE_STORE=true` is set. The harness sets that variable itself when it uses a `file://` tracking URI, so `mlflow ui` works out of the box; if you point MLflow at the store yourself (e.g. a script using `MlflowClient`), set it first.

##  Features

- 📚 **Document Upload & Indexing** - Upload PDF documents and automatically index them in Pinecone vector database
- 🔍 **Semantic Search** - Retrieve relevant document chunks using semantic embeddings
- 🌐 **Web Search Integration** - Real-time web search via Tavily API for current information
- 🤖 **Intelligent Routing** - LLM-powered agent that decides between RAG, web search, or direct answer
- 💬 **Interactive Chat** - Beautiful Streamlit UI with conversation history and session management
- 📊 **Execution Tracing** - View a per-node trace of how the agent processed your query (routing decision, a 200-character retrieved-content summary, and the judge's sufficiency verdict). The trace carries no chunk IDs or similarity scores, so it cannot show retrieval precision/recall.
- 🚀 **Containerised** - Docker Compose setup with a backend health check. No authentication or rate limiting is built in — see [Security Considerations](#-security-considerations) before exposing it.
- ⚡ **Groq LLM** - Groq API integration for LLM responses

## 🏗️ Architecture

```
┌─────────────────────┐
│   Streamlit UI      │ (Frontend)
│  - Chat Interface   │
│  - File Upload      │
│  - Trace Viewer     │
└──────────┬──────────┘
           │ HTTP/REST
           ▼
┌─────────────────────┐
│  FastAPI Backend    │ (Backend)
│  - Chat Endpoint    │
│  - Upload Endpoint  │
│  - Health Check     │
└──────────┬──────────┘
           │
    ┌──────┴──────┬──────────┬─────────┐
    ▼             ▼          ▼         ▼
┌────────┐  ┌──────────┐ ┌─────┐  ┌──────────┐
│LangGraph│ │Pinecone  │ │Groq │  │ Tavily   │
│ Agent   │ │ Vector DB│ │ LLM │  │Web Search│
└────────┘  └──────────┘ └─────┘  └──────────┘
```

## 📋 Prerequisites

- Python 3.12+
- Docker & Docker Compose (for containerized deployment)
- API Keys:
  - 🔑 **Groq API Key** - Get from [console.groq.com](https://console.groq.com)
  - 🔑 **Pinecone API Key** - Get from [pinecone.io](https://pinecone.io)
  - 🔑 **Tavily API Key** - Get from [tavily.com](https://tavily.com)

## 🚀 Quick Start

### Option 1: Docker Compose (Recommended)

```bash
# Clone the repository
git clone https://github.com/aminul01-g/groq-langgraph-rag.git
cd groq-langgraph-rag

# Create .env file with your API keys
cat > .env << EOF
GROQ_API_KEY=your_groq_api_key
PINECONE_API_KEY=your_pinecone_api_key
TAVILY_API_KEY=your_tavily_api_key
PINECONE_ENVIRONMENT=us-east-1
PINECONE_INDEX_NAME=rag-index
EOF

# Start all services
docker-compose up -d

# Access the services
# Frontend: http://localhost:8501
# Backend: http://localhost:8000
# API Docs: http://localhost:8000/docs
```

### Option 2: Local Development

#### Backend Setup

```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Create .env file
cat > .env << EOF
GROQ_API_KEY=your_groq_api_key
PINECONE_API_KEY=your_pinecone_api_key
TAVILY_API_KEY=your_tavily_api_key
EOF

# Run the backend
uvicorn main:app --reload
```

#### Frontend Setup (in another terminal)

```bash
cd frontend

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run Streamlit
streamlit run streamlit_app.py
```

## 📖 Usage

### Web Interface

1. **Chat Tab** 💬
   - Ask questions about your uploaded documents
   - Toggle web search on/off in the sidebar
   - View conversation history with timestamps
   - Messages are stored in session state

2. **Upload Documents Tab** 📤
   - Upload PDF files (one at a time)
   - View upload status and chunk count
   - Track all uploaded documents

3. **Trace Tab** 📊
   - View the per-node execution trace
   - Understand agent decision-making
   - See routing decisions and data flow (each retrieval step shows a 200-character content summary, not the full chunks)

### API Endpoints

#### Chat Endpoint
```bash
POST /chat/

Request:
{
    "session_id": "session_123",
    "query": "What is the capital of France?",
    "enable_web_search": true
}

Response:
{
    "response": "Paris is the capital of France...",
    "trace_events": [
        {
            "step": 1,
            "node_name": "router",
            "description": "Router decided: 'rag'",
            "event_type": "router_decision"
        },
        ...
    ]
}
```

#### Upload Document Endpoint
```bash
POST /upload-document/

Form Data:
- file: (PDF file)

Response:
{
    "message": "PDF successfully uploaded and indexed.",
    "filename": "document.pdf",
    "processed_chunks": 15
}
```

#### Health Check
```bash
GET /health

Response:
{
    "status": "ok"
}
```

## 🔧 Configuration

### Environment Variables

```env
# Groq Configuration
GROQ_API_KEY=gsk_xxxxx

# Pinecone Configuration
PINECONE_API_KEY=pcsk_xxxxx
PINECONE_ENVIRONMENT=us-east-1
PINECONE_INDEX_NAME=rag-index

# Tavily Configuration
TAVILY_API_KEY=tvly-xxxxx

# Embedding Model
EMBED_MODEL=sentence-transformers/all-MiniLM-L6-v2

# Data Directory
DOC_SOURCE_DIR=data
```

### Backend Configuration (backend/config.py)

- **Vector Database**: Pinecone serverless
- **Embedding Model**: sentence-transformers/all-MiniLM-L6-v2 (384 dimensions)
- **LLM Model**: openai/gpt-oss-120b (via Groq)
- **Chunk Size**: 1000 characters with 200 character overlap

### Frontend Configuration (frontend/.streamlit/config.toml)

- **Primary Color**: #10a37f (green)
- **Port**: 8501
- **Theme**: Dark with custom modern styling

## 📁 Project Structure

```
groq-langgraph-rag/
├── backend/
│   ├── agent.py              # LangGraph RAG agent
│   ├── config.py             # Configuration & API keys
│   ├── main.py               # FastAPI application
│   ├── vectorstore.py        # Pinecone integration
│   └── requirements.txt
│
├── frontend/
│   ├── streamlit_app.py      # Streamlit UI
│   ├── requirements.txt
│   └── .streamlit/
│       └── config.toml       # Streamlit configuration
│
├── Dockerfile.backend        # Backend container
├── Dockerfile.frontend       # Frontend container
├── docker-compose.yml        # Multi-container orchestration
├── .gitignore               # Git ignore rules
├── README.md                # This file
└── requirements.txt         # All dependencies
```

## 🔄 How It Works

### Chat Flow

1. **User Input** → Frontend sends query to backend
2. **Router Node** → LLM decides: RAG, Web Search, or Direct Answer
3. **RAG Node** (if selected) → Retrieves relevant document chunks
4. **Judge step** (inside the RAG node) → An LLM judge evaluates if the retrieved chunks are sufficient to answer; if not, the agent falls back to web search (when enabled)
5. **Web Node** (if needed) → Performs web search via Tavily
6. **Answer Node** → Generates final response using context
7. **Response** → Returns answer with execution trace

### Document Indexing

1. PDF file uploaded to backend
2. Text extracted using PyPDF
3. Text split into chunks (1000 chars, 200 char overlap)
4. Chunks converted to embeddings (384-dim vectors)
5. Embeddings stored in Pinecone vector database
6. Ready for semantic search queries

## 🐳 Docker Deployment

### Build Images
```bash
docker-compose build
```

### Start Services
```bash
docker-compose up -d
```

### View Logs
```bash
docker-compose logs -f backend
docker-compose logs -f frontend
```

### Stop Services
```bash
docker-compose down
```

### Clean Up
```bash
docker-compose down -v  # Remove volumes
```

## 🚨 Troubleshooting

### Backend Connection Issues
- Ensure backend is running on `http://localhost:8000`
- Check `API URL` in frontend sidebar
- Verify firewall isn't blocking port 8000

### API Key Errors
- Verify all keys in `.env` file
- Check keys are valid and not expired
- Ensure keys have proper permissions

### File Upload Issues
- Ensure file is a valid PDF
- Check file size isn't too large
- Verify `python-multipart` is installed
- Try uploading smaller PDFs first

### Streamlit Performance
- Clear browser cache
- Restart Streamlit app
- Check system resources
- Try `streamlit run streamlit_app.py --logger.level=debug`

### Docker Issues
```bash
# Check service health
docker-compose ps

# View detailed logs
docker-compose logs --tail=100

# Rebuild with no cache
docker-compose build --no-cache

# Reset everything
docker-compose down -v
docker-compose up -d --build
```

## 📊 Performance

No latency or throughput figures have been measured for this system. The figures previously listed here (~100 ms retrieval, ~200 ms embedding generation, 1–3 s LLM inference, 2–10 s end-to-end) were unmeasured estimates from the documentation, not results, and have been removed. The evaluation harness records per-request latency when a real run is made — see [docs/legacy/evaluation-harness.md](docs/legacy/evaluation-harness.md).

## 🔐 Security Considerations

- Store API keys in environment variables (never in code)
- Use `.env` file with `.gitignore`
- For production:
  - Use secrets management (AWS Secrets Manager, HashiCorp Vault)
  - Enable HTTPS/TLS
  - Set up authentication/authorization
  - Rate limiting on API endpoints
  - Run in isolated network

## 📚 Dependencies

### Backend
- `langgraph` - Agentic framework
- `langchain` - LLM orchestration
- `fastapi` - Web framework
- `uvicorn` - ASGI server
- `langchain-groq` - Groq LLM integration
- `langchain-pinecone` - Pinecone vector store
- `langchain-tavily` - Web search tool
- `langchain-huggingface` - Embeddings

### Frontend
- `streamlit` - Web UI framework
- `requests` - HTTP client

## 🤝 Contributing

Contributions welcome! Please:
1. Fork the repository
2. Create feature branch (`git checkout -b feature/amazing-feature`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing-feature`)
5. Open Pull Request

## 📝 License

This project is licensed under the MIT License - see LICENSE file for details.

## 📧 Support

For issues, questions, or suggestions:
- Open an issue on GitHub
- Check existing documentation
- Review execution traces for debugging

## 🙏 Acknowledgments

- **LangChain** - LLM framework
- **LangGraph** - Agentic orchestration
- **Groq** - Fast LLM inference
- **Pinecone** - Vector database
- **Tavily** - Web search API
- **Streamlit** - Frontend framework
- **FastAPI** - Backend framework

## 📈 Roadmap

- [ ] Multi-language support
- [ ] Advanced query expansion
- [ ] Custom prompt templates
- [ ] Document metadata filtering
- [ ] User authentication
- [ ] Analytics dashboard
- [ ] Response caching
- [ ] Batch document processing
- [ ] Export conversation as PDF
- [ ] Integration with more LLM providers

## 🔎 Evidence mapping (innovation mission)

The grounded core now has a deterministic **evidence map**: retrieved passages are
decomposed into sentence-level claims (with exact source offsets), compared pairwise,
and labelled as supporting, contradicting or related. Conflicting claims are grouped
into clusters so disagreement is shown instead of averaged away.

- Library: `src/grounded/evidence.py` (`build_evidence_map`)
- CLI: `grounded evidence "your question" --corpus eval/corpus [--json]`
- API: `POST /evidence` on `grounded-serve`
- Full design, market research and evaluation: [`docs/innovation/`](docs/innovation/)

The map is rule-based and reproducible; it is a disagreement *candidate generator*, not
an entailment engine (see the evaluation report for measured limits).

---

**Made with ❤️ for intelligent document Q&A**