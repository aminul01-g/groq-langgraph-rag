"""Normalized relational schema for RAG Studio.

Every tenant-owned row carries ``workspace_id``; all access paths filter on
it server-side. Vector payloads live in ``document_chunks.embedding`` (JSON)
for the portable local adapter and are mirrored into per-KB pgvector tables
by the pgvector adapter when PostgreSQL is used — relational data and vector
concerns stay behind the vector-store abstraction either way.
"""

from __future__ import annotations

import uuid

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)

from rag_studio.db import Base, utcnow


def _uuid() -> str:
    return uuid.uuid4().hex


class _Base(Base):
    __abstract__ = True

    id = Column(String(32), primary_key=True, default=_uuid)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class User(_Base):
    __tablename__ = "users"
    name = Column(String(200), nullable=False)
    email = Column(String(320), unique=True, nullable=False, index=True)
    password_hash = Column(String(512), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)


class Session(_Base):
    __tablename__ = "sessions"
    user_id = Column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    refresh_token_hash = Column(String(64), unique=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked = Column(Boolean, default=False, nullable=False)


class PasswordResetToken(_Base):
    __tablename__ = "password_reset_tokens"
    user_id = Column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash = Column(String(64), unique=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used = Column(Boolean, default=False, nullable=False)


class Workspace(_Base):
    __tablename__ = "workspaces"
    name = Column(String(200), nullable=False)
    slug = Column(String(200), nullable=False)
    owner_id = Column(String(32), ForeignKey("users.id"), nullable=False)
    __table_args__ = (UniqueConstraint("owner_id", "slug", name="uq_workspace_owner_slug"),)


class WorkspaceMember(_Base):
    __tablename__ = "workspace_members"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = Column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role = Column(String(20), nullable=False, default="member")  # owner|admin|member|viewer
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", name="uq_workspace_member"),)


class Provider(_Base):
    __tablename__ = "providers"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by = Column(String(32), ForeignKey("users.id"), nullable=False)
    name = Column(String(200), nullable=False)
    type = Column(String(40), nullable=False)  # mock|openai_compatible|anthropic|gemini|ollama|...
    base_url = Column(String(1024), nullable=True)
    encrypted_api_key = Column(Text, nullable=True)
    timeout_s = Column(Float, default=60.0, nullable=False)
    config = Column(
        JSON, default=dict, nullable=False
    )  # fallback_model_id, temperature defaults...


class AIModel(_Base):
    __tablename__ = "models"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider_id = Column(
        String(32), ForeignKey("providers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_id = Column(String(300), nullable=False)  # provider-side identifier
    display_name = Column(String(300), nullable=True)
    role = Column(String(20), nullable=False, default="chat")  # chat|embedding|rerank|vision
    dim = Column(Integer, nullable=True)
    capabilities = Column(JSON, default=dict, nullable=False)
    params = Column(JSON, default=dict, nullable=False)
    is_default = Column(Boolean, default=False, nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)
    __table_args__ = (
        UniqueConstraint("provider_id", "model_id", "role", name="uq_provider_model_role"),
    )


class KnowledgeBase(_Base):
    __tablename__ = "knowledge_bases"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by = Column(String(32), ForeignKey("users.id"), nullable=False)
    name = Column(String(200), nullable=False)
    description = Column(Text, default="", nullable=False)
    embedding_model_id = Column(String(32), ForeignKey("models.id"), nullable=True)
    vector_store = Column(String(40), default="local_exact", nullable=False)
    chunking_config = Column(JSON, default=dict, nullable=False)
    retrieval_config = Column(JSON, default=dict, nullable=False)
    kb_metadata = Column("metadata", JSON, default=dict, nullable=False)


class Document(_Base):
    __tablename__ = "documents"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kb_id = Column(
        String(32), ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    uploaded_by = Column(String(32), ForeignKey("users.id"), nullable=False)
    filename = Column(String(500), nullable=False)
    mime_type = Column(String(200), nullable=True)
    size_bytes = Column(Integer, default=0, nullable=False)
    sha256 = Column(String(64), nullable=False, index=True)
    storage_path = Column(String(1024), nullable=True)
    source_url = Column(String(2048), nullable=True)
    status = Column(
        String(20), default="queued", nullable=False, index=True
    )  # queued|processing|ready|failed|deleted
    version = Column(Integer, default=1, nullable=False)
    chunk_count = Column(Integer, default=0, nullable=False)
    char_count = Column(Integer, default=0, nullable=False)
    error = Column(Text, nullable=True)
    doc_metadata = Column(JSON, default=dict, nullable=False)


class DocumentVersion(_Base):
    __tablename__ = "document_versions"
    document_id = Column(
        String(32), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    storage_path = Column(String(1024), nullable=True)
    source_url = Column(String(2048), nullable=True)
    chunking_config = Column(JSON, default=dict, nullable=False)
    __table_args__ = (UniqueConstraint("document_id", "version", name="uq_document_version"),)


class IngestionJob(_Base):
    __tablename__ = "ingestion_jobs"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kb_id = Column(String(32), ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=True)
    document_id = Column(String(32), ForeignKey("documents.id", ondelete="CASCADE"), nullable=True)
    type = Column(String(30), default="ingest", nullable=False)  # ingest|graph_extract|evaluation
    status = Column(String(20), default="queued", nullable=False, index=True)
    stage = Column(String(40), nullable=True)
    progress = Column(Integer, default=0, nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    max_attempts = Column(Integer, default=3, nullable=False)
    idempotency_key = Column(String(200), unique=True, nullable=True)
    error = Column(Text, nullable=True)
    stats = Column(JSON, default=dict, nullable=False)


class DocumentChunk(_Base):
    __tablename__ = "document_chunks"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kb_id = Column(
        String(32), ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id = Column(
        String(32), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_version_id = Column(
        String(32), ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=True
    )
    chunk_id = Column(
        String(64), nullable=False, index=True
    )  # content-addressed id (grounded scheme)
    chunk_kind = Column(String(20), default="chunk", nullable=False)  # chunk|parent
    parent_id = Column(
        String(32), ForeignKey("document_chunks.id", ondelete="SET NULL"), nullable=True
    )
    parent_text = Column(Text, nullable=True)
    text = Column(Text, nullable=False)
    title = Column(String(500), default="", nullable=False)
    page = Column(Integer, nullable=True)
    section = Column(String(500), default="", nullable=False)
    start_offset = Column(Integer, default=0, nullable=False)
    end_offset = Column(Integer, default=0, nullable=False)
    chunk_index = Column(Integer, default=0, nullable=False)
    embedding = Column(JSON, nullable=True)
    embedding_model_id = Column(String(32), nullable=True)
    chunk_metadata = Column(JSON, default=dict, nullable=False)
    __table_args__ = (
        UniqueConstraint("document_version_id", "chunk_id", "chunk_kind", name="uq_doc_chunk"),
    )


class Conversation(_Base):
    __tablename__ = "conversations"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = Column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kb_id = Column(String(32), ForeignKey("knowledge_bases.id", ondelete="SET NULL"), nullable=True)
    model_id = Column(String(32), ForeignKey("models.id"), nullable=True)
    title = Column(String(300), default="New conversation", nullable=False)
    settings = Column(JSON, default=dict, nullable=False)


class Message(_Base):
    __tablename__ = "messages"
    conversation_id = Column(
        String(32), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role = Column(String(20), nullable=False)  # user|assistant|system
    content = Column(Text, nullable=False)
    citations = Column(JSON, default=list, nullable=False)
    trace_id = Column(
        String(32), ForeignKey("execution_traces.id", ondelete="SET NULL"), nullable=True
    )
    prompt_tokens = Column(Integer, default=0, nullable=False)
    completion_tokens = Column(Integer, default=0, nullable=False)


class RagPipeline(_Base):
    __tablename__ = "rag_pipelines"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kb_id = Column(String(32), ForeignKey("knowledge_bases.id", ondelete="SET NULL"), nullable=True)
    created_by = Column(String(32), ForeignKey("users.id"), nullable=False)
    name = Column(String(200), nullable=False)
    description = Column(Text, default="", nullable=False)
    current_version = Column(Integer, default=1, nullable=False)


class PipelineVersion(_Base):
    __tablename__ = "pipeline_versions"
    pipeline_id = Column(
        String(32), ForeignKey("rag_pipelines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version = Column(Integer, nullable=False)
    config = Column(JSON, default=dict, nullable=False)
    created_by = Column(String(32), ForeignKey("users.id"), nullable=False)
    __table_args__ = (UniqueConstraint("pipeline_id", "version", name="uq_pipeline_version"),)


class PipelineExecution(_Base):
    __tablename__ = "pipeline_executions"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pipeline_id = Column(
        String(32), ForeignKey("rag_pipelines.id", ondelete="SET NULL"), nullable=True
    )
    pipeline_version_id = Column(
        String(32), ForeignKey("pipeline_versions.id", ondelete="SET NULL"), nullable=True
    )
    trace_id = Column(
        String(32), ForeignKey("execution_traces.id", ondelete="SET NULL"), nullable=True
    )
    user_id = Column(String(32), ForeignKey("users.id"), nullable=True)
    status = Column(String(20), default="running", nullable=False)
    query = Column(Text, nullable=False)


class ExecutionTrace(_Base):
    __tablename__ = "execution_traces"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kb_id = Column(String(32), ForeignKey("knowledge_bases.id", ondelete="SET NULL"), nullable=True)
    conversation_id = Column(String(32), nullable=True)
    message_id = Column(String(32), nullable=True)
    kind = Column(String(30), default="rag", nullable=False)  # rag|pipeline|agent|evaluation
    query = Column(Text, nullable=False)
    rewritten_query = Column(Text, nullable=True)
    strategy = Column(String(200), nullable=True)
    provider_id = Column(String(32), nullable=True)
    model_id = Column(String(32), nullable=True)
    model_name = Column(String(300), default="", nullable=False)
    params = Column(JSON, default=dict, nullable=False)
    hits = Column(JSON, default=list, nullable=False)
    context = Column(Text, default="", nullable=False)
    answer = Column(Text, default="", nullable=False)
    abstained = Column(Boolean, default=False, nullable=False)
    timings_ms = Column(JSON, default=dict, nullable=False)
    prompt_tokens = Column(Integer, default=0, nullable=False)
    completion_tokens = Column(Integer, default=0, nullable=False)
    estimated_cost_usd = Column(Float, default=0.0, nullable=False)
    error = Column(Text, nullable=True)
    stages = Column(JSON, default=list, nullable=False)


class EvaluationDataset(_Base):
    __tablename__ = "evaluation_datasets"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by = Column(String(32), ForeignKey("users.id"), nullable=False)
    name = Column(String(200), nullable=False)
    description = Column(Text, default="", nullable=False)
    version = Column(String(50), default="1", nullable=False)


class EvaluationCase(_Base):
    __tablename__ = "evaluation_cases"
    dataset_id = Column(
        String(32),
        ForeignKey("evaluation_datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question = Column(Text, nullable=False)
    reference_answer = Column(Text, default="", nullable=False)
    relevant_chunk_ids = Column(JSON, default=list, nullable=False)
    relevant_doc_ids = Column(JSON, default=list, nullable=False)
    case_metadata = Column(JSON, default=dict, nullable=False)


class EvaluationExperiment(_Base):
    __tablename__ = "evaluation_experiments"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Nullable only for frozen-benchmark imports, which have no platform dataset row.
    dataset_id = Column(
        String(32),
        ForeignKey("evaluation_datasets.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    created_by = Column(String(32), ForeignKey("users.id"), nullable=False)
    name = Column(String(300), default="", nullable=False)
    kb_id = Column(String(32), ForeignKey("knowledge_bases.id", ondelete="SET NULL"), nullable=True)
    pipeline_id = Column(String(32), nullable=True)
    config = Column(JSON, default=dict, nullable=False)
    status = Column(
        String(20), default="queued", nullable=False, index=True
    )  # queued|running|completed|failed
    source = Column(String(40), default="platform", nullable=False)  # platform|frozen_benchmark
    metrics = Column(JSON, default=dict, nullable=False)
    error = Column(Text, nullable=True)


class EvaluationResult(_Base):
    __tablename__ = "evaluation_results"
    experiment_id = Column(
        String(32),
        ForeignKey("evaluation_experiments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    case_id = Column(
        String(32), ForeignKey("evaluation_cases.id", ondelete="CASCADE"), nullable=True
    )
    metrics = Column(JSON, default=dict, nullable=False)
    retrieved = Column(JSON, default=list, nullable=False)
    answer = Column(Text, default="", nullable=False)
    latency_ms = Column(Float, default=0.0, nullable=False)


class ApiKey(_Base):
    __tablename__ = "api_keys"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = Column(String(32), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(200), nullable=False)
    key_hash = Column(String(64), unique=True, nullable=False)
    prefix = Column(String(20), nullable=False)
    scopes = Column(JSON, default=list, nullable=False)  # read|write|admin
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    revoked = Column(Boolean, default=False, nullable=False)


class UsageRecord(_Base):
    __tablename__ = "usage_records"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = Column(String(32), nullable=True)
    provider_id = Column(String(32), nullable=True)
    model_id = Column(String(32), nullable=True)
    model_name = Column(String(300), default="", nullable=False)
    operation = Column(String(30), nullable=False)  # chat|embedding|rerank|judge
    prompt_tokens = Column(Integer, default=0, nullable=False)
    completion_tokens = Column(Integer, default=0, nullable=False)
    total_tokens = Column(Integer, default=0, nullable=False)
    estimated_cost_usd = Column(Float, default=0.0, nullable=False)
    estimated = Column(
        Boolean, default=True, nullable=False
    )  # locally estimated unless provider reported
    latency_ms = Column(Float, default=0.0, nullable=False)


class AuditLog(_Base):
    __tablename__ = "audit_logs"
    workspace_id = Column(String(32), nullable=True, index=True)
    user_id = Column(String(32), nullable=True, index=True)
    action = Column(String(100), nullable=False)
    resource_type = Column(String(100), default="", nullable=False)
    resource_id = Column(String(64), default="", nullable=False)
    audit_metadata = Column(JSON, default=dict, nullable=False)


class Entity(_Base):
    __tablename__ = "entities"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kb_id = Column(
        String(32), ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = Column(String(500), nullable=False)
    normalized = Column(String(500), nullable=False)
    entity_type = Column(String(100), default="concept", nullable=False)
    __table_args__ = (UniqueConstraint("kb_id", "normalized", "entity_type", name="uq_entity_kb"),)


class Relationship(_Base):
    __tablename__ = "relationships"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kb_id = Column(
        String(32), ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_entity_id = Column(
        String(32), ForeignKey("entities.id", ondelete="CASCADE"), nullable=False
    )
    target_entity_id = Column(
        String(32), ForeignKey("entities.id", ondelete="CASCADE"), nullable=False
    )
    relation = Column(String(200), nullable=False)
    document_id = Column(String(32), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    chunk_id = Column(String(64), nullable=True)  # content-addressed chunk id
    evidence = Column(Text, default="", nullable=False)
    confidence = Column(Float, default=0.5, nullable=False)


class Webhook(_Base):
    __tablename__ = "webhooks"
    workspace_id = Column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by = Column(String(32), ForeignKey("users.id"), nullable=False)
    url = Column(String(2048), nullable=False)
    events = Column(JSON, default=list, nullable=False)
    encrypted_secret = Column(Text, nullable=True)
    active = Column(Boolean, default=True, nullable=False)


class WebhookDelivery(_Base):
    __tablename__ = "webhook_deliveries"
    webhook_id = Column(
        String(32), ForeignKey("webhooks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event = Column(String(100), nullable=False)
    payload = Column(JSON, default=dict, nullable=False)
    status = Column(String(20), default="pending", nullable=False)
    response_code = Column(Integer, nullable=True)
    error = Column(Text, nullable=True)
    attempts = Column(Integer, default=0, nullable=False)
