"""AI provider management (encrypted credentials) and model registry."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from rag_studio.deps import (
    Principal,
    audit,
    get_db,
    get_principal,
    require_scope,
    require_workspace,
)
from rag_studio.models import AIModel, KnowledgeBase, Provider
from rag_studio.providers import TYPE_DEFAULTS, ProviderError, adapter_for_record, known_types
from rag_studio.schemas import ModelCreate, ModelUpdate, ProviderCreate, ProviderUpdate
from rag_studio.security import encrypt_secret
from rag_studio.serializers import model_out, provider_out

router = APIRouter(tags=["providers"])


@router.get("/providers/types")
def provider_types(principal: Principal = Depends(get_principal)):
    return known_types()


def _get_provider(db: Session, workspace_id: str, provider_id: str) -> Provider:
    provider = db.get(Provider, provider_id)
    if provider is None or provider.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "provider not found")
    return provider


def _get_model(db: Session, workspace_id: str, model_id: str) -> AIModel:
    model = db.get(AIModel, model_id)
    if model is None or model.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "model not found")
    return model


@router.get("/workspaces/{workspace_id}/providers")
def list_providers(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "viewer")
    require_scope(principal, "read")
    rows = (
        db.query(Provider)
        .filter(Provider.workspace_id == workspace_id)
        .order_by(Provider.created_at.asc())
        .all()
    )
    return [provider_out(p) for p in rows]


@router.post("/workspaces/{workspace_id}/providers", status_code=status.HTTP_201_CREATED)
def create_provider(
    workspace_id: str,
    payload: ProviderCreate,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "write")
    if payload.type not in TYPE_DEFAULTS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"unknown provider type: {payload.type}")
    provider = Provider(
        workspace_id=workspace_id,
        created_by=principal.user_id,
        name=payload.name.strip(),
        type=payload.type,
        base_url=payload.base_url or TYPE_DEFAULTS.get(payload.type),
        timeout_s=payload.timeout_s,
        config=payload.config or {},
        encrypted_api_key=encrypt_secret(payload.api_key, key=settings.encryption_key())
        if payload.api_key
        else None,
    )
    db.add(provider)
    db.flush()
    audit(
        db,
        action="provider.created",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="provider",
        resource_id=provider.id,
    )
    db.commit()
    db.refresh(provider)
    return provider_out(provider)


@router.get("/workspaces/{workspace_id}/providers/{provider_id}")
def get_provider(
    workspace_id: str,
    provider_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "viewer")
    return provider_out(_get_provider(db, workspace_id, provider_id))


@router.patch("/workspaces/{workspace_id}/providers/{provider_id}")
def update_provider(
    workspace_id: str,
    provider_id: str,
    payload: ProviderUpdate,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "write")
    provider = _get_provider(db, workspace_id, provider_id)
    if payload.name:
        provider.name = payload.name.strip()
    if payload.base_url is not None:
        provider.base_url = payload.base_url or TYPE_DEFAULTS.get(provider.type)
    if payload.timeout_s is not None:
        provider.timeout_s = payload.timeout_s
    if payload.config is not None:
        provider.config = payload.config
    if payload.api_key is not None:
        provider.encrypted_api_key = (
            encrypt_secret(payload.api_key, key=settings.encryption_key())
            if payload.api_key
            else None
        )
    audit(
        db,
        action="provider.updated",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="provider",
        resource_id=provider.id,
    )
    db.commit()
    db.refresh(provider)
    return provider_out(provider)


@router.delete("/workspaces/{workspace_id}/providers/{provider_id}")
def delete_provider(
    workspace_id: str,
    provider_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "write")
    provider = _get_provider(db, workspace_id, provider_id)
    for kb in db.query(KnowledgeBase).filter(KnowledgeBase.workspace_id == workspace_id).all():
        model = db.get(AIModel, kb.embedding_model_id or "")
        if model is not None and model.provider_id == provider_id:
            kb.embedding_model_id = None
    db.flush()
    db.query(AIModel).filter(AIModel.provider_id == provider_id).delete(synchronize_session=False)
    db.flush()
    db.delete(provider)
    audit(
        db,
        action="provider.deleted",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="provider",
        resource_id=provider_id,
    )
    db.commit()
    return {"detail": "provider deleted"}


@router.post("/workspaces/{workspace_id}/providers/{provider_id}/test-connection")
def test_provider(
    workspace_id: str,
    provider_id: str,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "viewer")
    provider = _get_provider(db, workspace_id, provider_id)
    adapter = adapter_for_record(provider, encryption_key=settings.encryption_key())
    health = adapter.health()
    return {
        "provider_id": provider.id,
        "type": provider.type,
        "capabilities": adapter.capabilities(),
        **health,
    }


@router.get("/workspaces/{workspace_id}/providers/{provider_id}/discover-models")
def discover_models(
    workspace_id: str,
    provider_id: str,
    request: Request,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    settings = request.app.state.settings
    require_workspace(db, principal, workspace_id, "viewer")
    provider = _get_provider(db, workspace_id, provider_id)
    adapter = adapter_for_record(provider, encryption_key=settings.encryption_key())
    try:
        return adapter.list_models()
    except ProviderError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc


@router.post(
    "/workspaces/{workspace_id}/providers/{provider_id}/import-models",
    status_code=status.HTTP_201_CREATED,
)
def import_models(
    workspace_id: str,
    provider_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "write")
    provider = _get_provider(db, workspace_id, provider_id)
    created = []
    for item in payload.get("models", []):
        mid = str(item.get("id") or item.get("model_id") or "").strip()
        if not mid:
            continue
        role = str(item.get("role") or ("embedding" if "embed" in mid.lower() else "chat"))
        if role not in {"chat", "embedding", "rerank", "vision"}:
            # e.g. discovered ASR/TTS/guard models ("audio") have no usable
            # role in this platform — skip instead of mis-registering as chat.
            continue
        existing = (
            db.query(AIModel)
            .filter(
                AIModel.provider_id == provider.id, AIModel.model_id == mid, AIModel.role == role
            )
            .one_or_none()
        )
        if existing is not None:
            created.append(existing)
            continue
        row = AIModel(
            workspace_id=workspace_id,
            provider_id=provider.id,
            model_id=mid,
            role=role,
            dim=item.get("dim"),
            capabilities=item.get("capabilities") or {},
        )
        db.add(row)
        db.flush()
        created.append(row)
    audit(
        db,
        action="provider.models_imported",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="provider",
        resource_id=provider.id,
        metadata={"count": len(created)},
    )
    db.commit()
    return [model_out(m) for m in created]


# --------------------------------------------------------------------- models


@router.get("/workspaces/{workspace_id}/models")
def list_models(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "viewer")
    rows = (
        db.query(AIModel)
        .filter(AIModel.workspace_id == workspace_id)
        .order_by(AIModel.role.asc(), AIModel.created_at.asc())
        .all()
    )
    return [model_out(m) for m in rows]


@router.post("/workspaces/{workspace_id}/models", status_code=status.HTTP_201_CREATED)
def create_model(
    workspace_id: str,
    payload: ModelCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "write")
    provider = _get_provider(db, workspace_id, payload.provider_id)
    existing = (
        db.query(AIModel)
        .filter(
            AIModel.provider_id == provider.id,
            AIModel.model_id == payload.model_id,
            AIModel.role == payload.role,
        )
        .one_or_none()
    )
    if existing is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "model already registered for this provider/role"
        )
    row = AIModel(
        workspace_id=workspace_id,
        provider_id=provider.id,
        model_id=payload.model_id,
        display_name=payload.display_name,
        role=payload.role,
        dim=payload.dim,
        capabilities=payload.capabilities,
        params=payload.params,
    )
    db.add(row)
    audit(
        db,
        action="model.created",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="model",
        resource_id=row.id,
    )
    db.commit()
    db.refresh(row)
    return model_out(row)


@router.patch("/workspaces/{workspace_id}/models/{model_id}")
def update_model(
    workspace_id: str,
    model_id: str,
    payload: ModelUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "write")
    row = _get_model(db, workspace_id, model_id)
    if payload.display_name is not None:
        row.display_name = payload.display_name
    if payload.role is not None:
        row.role = payload.role
    if payload.params is not None:
        row.params = payload.params
    if payload.enabled is not None:
        row.enabled = payload.enabled
    if payload.is_default is not None:
        if payload.is_default:
            for other in (
                db.query(AIModel)
                .filter(AIModel.workspace_id == workspace_id, AIModel.role == row.role)
                .all()
            ):
                other.is_default = False
        row.is_default = payload.is_default
    audit(
        db,
        action="model.updated",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="model",
        resource_id=row.id,
    )
    db.commit()
    db.refresh(row)
    return model_out(row)


@router.post("/workspaces/{workspace_id}/models/{model_id}/set-default")
def set_default_model(
    workspace_id: str,
    model_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "write")
    row = _get_model(db, workspace_id, model_id)
    for other in (
        db.query(AIModel)
        .filter(AIModel.workspace_id == workspace_id, AIModel.role == row.role)
        .all()
    ):
        other.is_default = False
    row.is_default = True
    db.commit()
    db.refresh(row)
    return model_out(row)


@router.delete("/workspaces/{workspace_id}/models/{model_id}")
def delete_model(
    workspace_id: str,
    model_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    require_scope(principal, "write")
    row = _get_model(db, workspace_id, model_id)
    for kb in (
        db.query(KnowledgeBase)
        .filter(
            KnowledgeBase.workspace_id == workspace_id, KnowledgeBase.embedding_model_id == model_id
        )
        .all()
    ):
        kb.embedding_model_id = None
    db.delete(row)
    audit(
        db,
        action="model.deleted",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="model",
        resource_id=model_id,
    )
    db.commit()
    return {"detail": "model deleted"}
