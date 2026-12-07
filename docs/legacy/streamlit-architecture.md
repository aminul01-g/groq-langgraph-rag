# 🏗️ System Architecture & Diagrams

## System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        User Browser                             │
│                     (Web Browser)                               │
└──────────────────────────┬──────────────────────────────────────┘
                           │ HTTP/REST
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                   Streamlit Frontend                            │
│              (Port 8501 - Responsive UI)                        │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐         │
│  │  Chat    │  │  Upload  │  │  Trace   │  │ Config   │         │
│  │   Tab    │  │   Tab    │  │   Tab    │  │ Sidebar  │         │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘         │
└──────────────────────────┬──────────────────────────────────────┘
                           │ POST /chat
                           │ POST /upload-document
                           │ GET /health
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                    FastAPI Backend                              │
│              (Port 8000 - REST API)                             │
│  ┌────────────────────────────────────────────────────────┐     │
│  │              API Endpoints                             │     │
│  │  • POST /chat/ → Agent Streaming                       │     │
│  │  • POST /upload-document/ → Document Processing        │     │
│  │  • GET /health → Service Health                        │     │
│  └────────────────────────────────────────────────────────┘     │
└──────────┬─────────────────────────────────────────────────────┘
           │
      ┌────┴─────────────────────────────────────────┐
      │                                              │
      ▼                                              ▼
┌─────────────┐                          ┌──────────────────┐
│ LangGraph   │                          │ Pinecone Vector  │
│   Agent     │◄─────────────────────────┤ Database         │
│             │                          │ (Embeddings)     │
│ ┌─────────┐ │                          │                  │
│ │ Router  │ │                          │ • Chunk Storage  │
│ └────┬────┘ │                          │ • Semantic Search│
│      │      │                          └──────────────────┘
│ ┌────▼────┐ │
│ │ RAG     │ │
│ │ Lookup  │ │
│ └────┬────┘ │
│      │      │
│ ┌────▼───────────┐                    ┌──────────────────┐
│ │ Judge/         │                    │ Groq LLM         │
│ │ Web Search     │◄───────────────────┤ (Inference)      │
│ │ Decision       │                    │                  │
│ └────┬───────────┘                    │ • Router LLM     │
│      │                                │ • Judge LLM      │
│ ┌────▼────┐                           │ • Answer LLM     │
│ │ Answer  │                           └──────────────────┘
│ │ Node    │
│ └────┬────┘
│      │                                ┌──────────────────┐
│      └───────────────────────────────►│ Tavily Web       │
│                                       │ Search API       │
│ (All Nodes Update State)              │                  │
│                                       │ • Real-time Data │
│                                       │ • Current Info   │
│                                       └──────────────────┘
└─────────────────────────────────────────────────────────────────┘
```

## Query Processing Flow

```
User Query
    │
    ▼
┌─────────────────────┐
│  ROUTER NODE        │
│  Decision Logic     │
├─────────────────────┤
│ Analyze: "What is   │
│ the capital of      │
│ France?"            │
│                     │
│ Route: RAG          │
└──────┬──────┬───────┘
       │      │
       │      └──────────────────┐
       │                         │
       ▼                         ▼
   ┌───────────┐          ┌─────────────┐
   │ RAG NODE  │          │ ANSWER NODE │
   │ Lookup    │          │ (Direct LLM)│
   └─────┬─────┘          └─────────────┘
         │
         ▼
   ┌──────────────────┐
   │ Retrieve Chunks  │
   │ from Pinecone    │
   │ K=3 documents    │
   └────────┬─────────┘
            │
            ▼
   ┌──────────────────┐
   │ JUDGE NODE       │
   │ Evaluate if      │
   │ sufficient?      │
   ├──────────────────┤
   │ "Yes, sufficient"│
   └────────┬─────────┘
            │
            ├──────────────────┐
            │                  │
      YES   │                  │ NO (if insufficient)
            │                  │
            ▼                  ▼
    ┌────────────────┐   ┌──────────────────┐
    │ Route: ANSWER  │   │ Route: WEB       │
    └────────┬───────┘   │ (if enabled)     │
             │           └────────┬─────────┘
             │                    │
             └─────────┬──────────┘
                       │
                       ▼
            ┌────────────────────────┐
            │ WEB SEARCH NODE (if)   │
            │ Get current info       │
            │ from Tavily            │
            └────────────┬───────────┘
                         │
                         ▼
            ┌────────────────────────┐
            │ ANSWER NODE            │
            │ Generate Final Answer  │
            │ with ALL context       │
            └────────────┬───────────┘
                         │
                         ▼
            ┌────────────────────────┐
            │ Return Response        │
            │ + Trace Events         │
            │ + Execution Steps      │
            └────────────────────────┘
```

## Document Processing Pipeline

```
User Uploads PDF
      │
      ▼
┌──────────────────┐
│  File Validation │
│  Check PDF type  │
│  Check file size │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│  Text Extraction │
│  PyPDF Loader    │
│  Page by Page    │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│  Text Splitting  │
│  Chunk Size: 1KB │
│  Overlap: 200C   │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│  Embedding Gen   │
│  HuggingFace     │
│  384-dim vectors │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│ Pinecone Index   │
│ Store Embeddings │
│ + Metadata       │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│  Confirmation    │
│  Send Summary    │
│  to Frontend     │
└──────────────────┘
```

## Session State Management

```
┌─────────────────────────────────────────┐
│      Streamlit Session State            │
│                                         │
│  ┌─────────────────────────────────┐    │
│  │ messages: List[Dict]            │    │
│  │ ├─ role: "user" | "assistant"   │    │
│  │ ├─ content: str                 │    │
│  │ ├─ timestamp: str               │    │
│  │ └─ trace_events: List (opt)     │    │
│  └─────────────────────────────────┘    │
│                                         │
│  ┌─────────────────────────────────┐    │
│  │ session_id: str                 │    │
│  │ Unique per browser session      │    │
│  └─────────────────────────────────┘    │
│                                         │
│  ┌─────────────────────────────────┐    │
│  │ uploaded_documents: List[str]   │    │
│  │ Tracks all PDF uploads          │    │
│  └─────────────────────────────────┘    │
│                                         │
└─────────────────────────────────────────┘
```

## Data Flow Diagram

```
┌─────────────┐
│   Frontend  │
│  (Streamlit)│
└──────┬──────┘
       │ POST /chat
       │ {session_id, query, enable_web_search}
       │
       ▼
┌─────────────────────┐
│  FastAPI Backend    │
│                     │
│  1. Parse Request   │─────┐
│  2. Call Agent      │     │
│  3. Stream Response │     │
│  4. Return Events   │     │
└─────────┬───────────┘     │
          │                 │
          ▼                 ▼
    ┌──────────────┐    ┌──────────────┐
    │ LangGraph    │    │ Pinecone     │
    │ Agent Logic  │◄───┤ Vector DB    │
    └──────┬───────┘    └──────────────┘
           │
           ├─ Groq API ────┐
           │               │
           │      ┌────────▼───────┐
           │      │  Tavily Search │
           │      └────────────────┘
           │
           ▼
    ┌─────────────┐
    │  Response   │
    │  + Trace    │
    │  Events     │
    └──────┬──────┘
           │ JSON
           ▼
    ┌─────────────┐
    │  Frontend   │
    │  Display    │
    │  Results    │
    └─────────────┘
```

## Docker Container Network

```
┌─────────────────────────────────────────────────────┐
│          Docker Network: rag-network                │
│                                                     │
│  ┌──────────────────┐    ┌──────────────────────┐   │
│  │  Backend Service │    │  Frontend Service    │   │
│  │  (FastAPI)       │    │  (Streamlit)         │   │
│  │                  │    │                      │   │
│  │  Port: 8000      │    │  Port: 8501          │   │
│  │  Container Host  │    │  Container Host      │   │
│  │  rag-chatbot-    │    │  rag-chatbot-        │   │
│  │  backend         │    │  frontend            │   │
│  │                  │    │                      │   │
│  │ ┌──────────────┐ │    │ Network:             │   │
│  │ │ /app volume  │ │    │ Can reach backend    │   │
│  │ │ SQLite DB    │ │    │ at: backend:8000     │   │
│  │ └──────────────┘ │    └──────────────────────┘   │
│  └──────────────────┘                               │
│                                                     │
│  External Access:                                   │
│  • Frontend: localhost:8501                         │
│  • Backend: localhost:8000                          │
│  • Internal: container-name:port                    │
└─────────────────────────────────────────────────────┘
```

## Technology Stack

```
┌─────────────────────────────────────────────────────┐
│                 Frontend Layer                      │
│  ┌──────────────────────────────────────────────┐   │
│  │  Streamlit 1.31.1                            │   │
│  │  ├─ UI Components                            │   │
│  │  ├─ Session State Management                 │   │
│  │  ├─ File Upload Handling                     │   │
│  │  └─ Real-time Updates                        │   │
│  └──────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────┘
                       │ HTTP/REST
                       ▼
┌─────────────────────────────────────────────────────┐
│                API Layer                            │
│  ┌──────────────────────────────────────────────┐   │
│  │  FastAPI + Uvicorn                           │   │
│  │  ├─ Request Validation                       │   │
│  │  ├─ Response Serialization                   │   │
│  │  ├─ Error Handling                           │   │
│  │  └─ OpenAPI Documentation                    │   │
│  └──────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────┘
                       │
    ┌──────────────────┼──────────────────┐
    │                  │                  │
    ▼                  ▼                  ▼
┌──────────┐      ┌──────────┐      ┌──────────┐
│ LangGraph│      │ LangChain│      │  Groq    │
│  (Agent) │      │(Agents)  │      │   LLM    │
└──────────┘      └──────────┘      └──────────┘
    │
    ├─────────────────┬──────────────┬──────────┐
    │                 │              │          │
    ▼                 ▼              ▼          ▼
┌──────────┐  ┌────────────┐  ┌─────────┐ ┌───────────┐
│Pinecone  │  │HuggingFace │  │Tavily   │ │ SQLite    │
│ Vector DB│  │Embeddings  │  │ Search  │ │ Checkpointer
└──────────┘  └────────────┘  └─────────┘ └───────────┘
```

---

## Performance Characteristics

No latency or throughput figures have been measured for this system. The
latency figures previously listed in this section were unmeasured
estimates from the documentation, not results, and have been removed.

Latency is measured by the evaluation harness: when a real evaluation run
is made against the live system, the harness records per-request latency
for every question it asks. No such run has been made yet — see
EVALUATION.md for the protocol and for what has actually been run so far.

---

This architecture ensures:
- Scalability through cloud services
- Reliability with health checks
- Performance with optimized APIs
- Maintainability with clean separation
- Flexibility for future enhancements
