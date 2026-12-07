"""Request-scoped dependencies: session, principal, workspace authorization."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from rag_studio.db import utcnow
from rag_studio.models import ApiKey, AuditLog, User, WorkspaceMember
from rag_studio.security import decode_access_token, hash_token

ROLE_RANK = {"viewer": 1, "member": 2, "admin": 3, "owner": 4}


@dataclass
class Principal:
    user: User
    api_key: ApiKey | None = None
    session_id: str | None = None

    @property
    def user_id(self) -> str:
        return self.user.id

    @property
    def scopes(self) -> list[str]:
        return list(self.api_key.scopes or []) if self.api_key else ["admin"]


def get_settings(request: Request):
    return request.app.state.settings


def get_db(request: Request):
    factory = request.app.state.session_factory
    session = factory()
    try:
        yield session
    finally:
        session.close()


def get_principal(
    request: Request,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> Principal:
    settings = request.app.state.settings
    token = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    candidate = x_api_key or token
    if not candidate:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "authentication required")
    if candidate.startswith("rsk_"):
        key_row = (
            db.query(ApiKey)
            .filter(ApiKey.key_hash == hash_token(candidate), ApiKey.revoked.is_(False))
            .one_or_none()
        )
        if key_row is None or (key_row.expires_at is not None and key_row.expires_at < utcnow()):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired API key")
        user = db.get(User, key_row.user_id)
        if user is None or not user.is_active:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "API key owner is inactive")
        key_row.last_used_at = utcnow()
        db.commit()
        return Principal(user=user, api_key=key_row)
    try:
        payload = decode_access_token(candidate, secret=settings.jwt_key())
    except Exception:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "invalid or expired access token"
        ) from None
    from rag_studio.models import Session as AuthSession

    stored = db.get(AuthSession, str(payload.get("sid", "")))
    if (
        stored is None
        or stored.revoked
        or stored.expires_at.replace(tzinfo=None) < utcnow().replace(tzinfo=None)
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "session expired or revoked")
    user = db.get(User, str(payload.get("sub", "")))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "user is inactive")
    return Principal(user=user, session_id=stored.id)


def require_scope(principal: Principal, scope: str) -> None:
    if principal.api_key is None:
        return
    scopes = principal.scopes
    if scope == "read" and any(s in scopes for s in ("read", "write", "admin")):
        return
    if scope == "write" and any(s in scopes for s in ("write", "admin")):
        return
    if scope == "admin" and "admin" in scopes:
        return
    raise HTTPException(status.HTTP_403_FORBIDDEN, f"API key lacks required scope: {scope}")


def workspace_role(db: Session, principal: Principal, workspace_id: str) -> str | None:
    member = (
        db.query(WorkspaceMember)
        .filter(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == principal.user_id,
        )
        .one_or_none()
    )
    if member is not None:
        return member.role
    # API keys are bound to one workspace; a key may act only there.
    if principal.api_key is not None and principal.api_key.workspace_id == workspace_id:
        return (
            "admin"
            if "admin" in principal.scopes
            else ("member" if "write" in principal.scopes else "viewer")
        )
    return None


def require_workspace(
    db: Session, principal: Principal, workspace_id: str, min_role: str = "viewer"
) -> str:
    role = workspace_role(db, principal, workspace_id)
    if role is None:
        # 404 (not 403) so workspace existence is never leaked across tenants.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "workspace not found")
    if ROLE_RANK[role] < ROLE_RANK[min_role]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"requires role {min_role} or above")
    return role


def audit(
    db: Session,
    *,
    action: str,
    user_id: str | None = None,
    workspace_id: str | None = None,
    resource_type: str = "",
    resource_id: str = "",
    metadata: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            workspace_id=workspace_id,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            audit_metadata=metadata or {},
        )
    )
