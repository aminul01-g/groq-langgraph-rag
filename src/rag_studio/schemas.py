"""Pydantic request/response contracts for the platform API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=200)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class ProfileUpdate(BaseModel):
    name: str | None = None


class PasswordResetRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=200)


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    seed_mock_provider: bool = True


class WorkspaceUpdate(BaseModel):
    name: str | None = None


class MemberInvite(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: str = Field(default="member", pattern="^(owner|admin|member|viewer)$")


class MemberRoleUpdate(BaseModel):
    role: str = Field(pattern="^(admin|member|viewer)$")


class ProviderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    type: str = Field(min_length=1, max_length=40)
    base_url: str | None = None
    api_key: str | None = None
    timeout_s: float = 60.0
    config: dict[str, Any] = Field(default_factory=dict)


class ProviderUpdate(BaseModel):
    name: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    timeout_s: float | None = None
    config: dict[str, Any] | None = None


class ModelCreate(BaseModel):
    provider_id: str
    model_id: str = Field(min_length=1, max_length=300)
    display_name: str | None = None
    role: str = Field(default="chat", pattern="^(chat|embedding|rerank|vision)$")
    dim: int | None = None
    capabilities: dict[str, Any] = Field(default_factory=dict)
    params: dict[str, Any] = Field(default_factory=dict)


class ModelUpdate(BaseModel):
    display_name: str | None = None
    role: str | None = None
    params: dict[str, Any] | None = None
    enabled: bool | None = None
    is_default: bool | None = None


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    embedding_model_id: str | None = None
    vector_store: str = "local_exact"
    chunking_config: dict[str, Any] = Field(default_factory=dict)
    retrieval_config: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    embedding_model_id: str | None = None
    vector_store: str | None = None
    chunking_config: dict[str, Any] | None = None
    retrieval_config: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None


class DocumentMetadataUpdate(BaseModel):
    filename: str | None = None
    doc_metadata: dict[str, Any] | None = None


class UrlIngestRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)
    filename: str | None = None
    doc_metadata: dict[str, Any] = Field(default_factory=dict)


class RagConfig(BaseModel):
    strategy: str = "hybrid"  # dense|bm25|hybrid
    top_k: int = Field(default=5, ge=1, le=50)
    candidates: int = Field(default=100, ge=1, le=500)
    similarity_threshold: float | None = None
    rewrite_query: bool = False
    multi_query: int = Field(default=1, ge=1, le=5)
    rerank: bool = False
    rerank_model_id: str | None = None
    compress_context: bool = False
    parent_child: bool = False
    grounded_mode: str = Field(default="strict", pattern="^(strict|assisted|general)$")
    doc_ids: list[str] | None = None
    metadata_filters: dict[str, Any] | None = None
    max_context_chars: int = Field(default=12000, ge=1000, le=100000)


class AskRequest(BaseModel):
    query: str = Field(min_length=1, max_length=8000)
    kb_id: str | None = None
    kb_ids: list[str] | None = None
    model_id: str | None = None
    pipeline_id: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    config: RagConfig | None = None


class ConversationCreate(BaseModel):
    kb_id: str | None = None
    model_id: str | None = None
    title: str = "New conversation"
    settings: dict[str, Any] = Field(default_factory=dict)


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    model_id: str | None = None
    kb_id: str | None = None
    pipeline_id: str | None = None
    temperature: float | None = None
    config: RagConfig | None = None


class PipelineCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    kb_id: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class PipelineVersionCreate(BaseModel):
    config: dict[str, Any] = Field(default_factory=dict)


class PipelineExecute(BaseModel):
    query: str = Field(min_length=1, max_length=8000)
    kb_id: str | None = None
    model_id: str | None = None


class DatasetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    version: str = "1"


class CaseCreate(BaseModel):
    question: str = Field(min_length=1)
    reference_answer: str = ""
    relevant_chunk_ids: list[str] = Field(default_factory=list)
    relevant_doc_ids: list[str] = Field(default_factory=list)
    case_metadata: dict[str, Any] = Field(default_factory=dict)


class CasesBulkImport(BaseModel):
    cases: list[CaseCreate] = Field(min_length=1)


class ExperimentCreate(BaseModel):
    name: str = ""
    kb_id: str | None = None
    pipeline_id: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    scopes: list[str] = Field(default_factory=lambda: ["read"])
    expires_days: int | None = None


class WebhookCreate(BaseModel):
    url: str = Field(min_length=8, max_length=2048)
    events: list[str] = Field(default_factory=lambda: ["ingestion.completed", "ingestion.failed"])
    secret: str | None = None


class AgentRunRequest(BaseModel):
    task_type: str = Field(
        default="research", pattern="^(research|summarize|compare|extract|contradiction|report)$"
    )
    prompt: str = Field(min_length=1, max_length=8000)
    kb_ids: list[str] = Field(min_length=1)
    model_id: str | None = None
    max_steps: int = Field(default=12, ge=1, le=30)


class ResearchBriefRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    kb_ids: list[str] = Field(min_length=1)
    model_id: str | None = None


class GraphExtractRequest(BaseModel):
    document_ids: list[str] | None = None
