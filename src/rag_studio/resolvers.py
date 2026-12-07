"""Model resolution, usage accounting, and workspace bootstrap seeding."""

from __future__ import annotations

import time

from sqlalchemy.orm import Session

from rag_studio.models import AIModel, KnowledgeBase, Provider, UsageRecord
from rag_studio.providers import ProviderError, adapter_for_record

BATCH_SIZE = 32


def resolve_model(
    db: Session,
    *,
    workspace_id: str,
    role: str,
    model_id: str | None = None,
    kb: KnowledgeBase | None = None,
) -> AIModel | None:
    if model_id:
        row = db.get(AIModel, model_id)
        if row is None or row.workspace_id != workspace_id or not row.enabled:
            raise ProviderError("selected model is unavailable in this workspace")
        return row
    if role == "embedding" and kb is not None and kb.embedding_model_id:
        row = db.get(AIModel, kb.embedding_model_id)
        if row is not None and row.workspace_id == workspace_id and row.enabled:
            return row
    row = (
        db.query(AIModel)
        .filter(
            AIModel.workspace_id == workspace_id, AIModel.role == role, AIModel.enabled.is_(True)
        )
        .order_by(AIModel.is_default.desc(), AIModel.created_at.asc())
        .first()
    )
    return row


def resolve_adapter(db: Session, settings, model: AIModel):
    provider = db.get(Provider, model.provider_id)
    if provider is None:
        raise ProviderError("model has no provider configured")
    return provider, adapter_for_record(provider, encryption_key=settings.encryption_key())


def embed_texts(
    db: Session,
    settings,
    *,
    workspace_id: str,
    kb: KnowledgeBase | None,
    texts: list[str],
    model_id: str | None = None,
):
    """Embed texts with the resolved embedding model. Returns (vectors, model_row|None)."""
    model = resolve_model(db, workspace_id=workspace_id, role="embedding", model_id=model_id, kb=kb)
    if model is None:
        raise ProviderError(
            "no embedding model configured: add a provider and select an embedding model "
            "(the seeded Mock provider works with no API key)"
        )
    provider, adapter = resolve_adapter(db, settings, model)
    started = time.perf_counter()
    vectors: list[list[float]] = []
    for i in range(0, len(texts), BATCH_SIZE):
        batch = texts[i : i + BATCH_SIZE]
        vectors.extend(adapter.embed(batch, model.model_id))
    latency_ms = (time.perf_counter() - started) * 1000.0
    if model.dim is None and vectors:
        model.dim = len(vectors[0])
    record_usage(
        db,
        workspace_id=workspace_id,
        provider_id=provider.id,
        model=model,
        operation="embedding",
        prompt_tokens=sum(max(1, len(t) // 4) for t in texts),
        completion_tokens=0,
        latency_ms=latency_ms / max(1, len(texts) // BATCH_SIZE or 1),
    )
    return vectors, model


def record_usage(
    db: Session,
    *,
    workspace_id: str,
    provider_id: str | None,
    model: AIModel | None,
    operation: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    estimated_cost_usd: float = 0.0,
    latency_ms: float = 0.0,
    estimated: bool = True,
    user_id: str | None = None,
) -> None:
    db.add(
        UsageRecord(
            workspace_id=workspace_id,
            user_id=user_id,
            provider_id=provider_id,
            model_id=model.id if model else None,
            model_name=model.model_id if model else "",
            operation=operation,
            prompt_tokens=int(prompt_tokens),
            completion_tokens=int(completion_tokens),
            total_tokens=int(prompt_tokens) + int(completion_tokens),
            estimated_cost_usd=float(estimated_cost_usd),
            estimated=estimated,
            latency_ms=float(latency_ms),
        )
    )


def seed_mock_workspace(db: Session, *, workspace_id: str, user_id: str) -> dict:
    """Create the keyless Mock provider + chat/embedding models for a new workspace."""
    provider = Provider(
        workspace_id=workspace_id,
        created_by=user_id,
        name="Mock provider (keyless)",
        type="mock",
        timeout_s=30.0,
    )
    db.add(provider)
    db.flush()
    chat = AIModel(
        workspace_id=workspace_id,
        provider_id=provider.id,
        model_id="mock-chat",
        display_name="Mock chat",
        role="chat",
        is_default=True,
        params={"temperature": 0.0},
    )
    embed = AIModel(
        workspace_id=workspace_id,
        provider_id=provider.id,
        model_id="mock-embed",
        display_name="Mock embeddings (hashing, test-only)",
        role="embedding",
        dim=256,
        is_default=True,
    )
    db.add_all([chat, embed])
    db.flush()
    return {"provider_id": provider.id, "chat_model_id": chat.id, "embedding_model_id": embed.id}
