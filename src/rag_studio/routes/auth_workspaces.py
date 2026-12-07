"""Authentication, sessions, password reset, workspaces and membership."""

from __future__ import annotations

import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from rag_studio.db import utcnow
from rag_studio.deps import (
    Principal,
    audit,
    get_db,
    get_principal,
    require_scope,
    require_workspace,
)
from rag_studio.models import PasswordResetToken, User, Workspace, WorkspaceMember
from rag_studio.models import Session as AuthSession
from rag_studio.resolvers import seed_mock_workspace
from rag_studio.schemas import (
    LoginRequest,
    MemberInvite,
    MemberRoleUpdate,
    PasswordResetConfirm,
    PasswordResetRequest,
    ProfileUpdate,
    RefreshRequest,
    RegisterRequest,
    WorkspaceCreate,
    WorkspaceUpdate,
)
from rag_studio.security import (
    create_access_token,
    generate_reset_token,
    hash_password,
    hash_token,
    new_refresh_token,
    verify_password,
)
from rag_studio.serializers import member_out, user_out, workspace_out

router = APIRouter(tags=["auth"])


def _issue_session(db: Session, settings, user: User, response: Response) -> dict:
    refresh = new_refresh_token()
    expires = utcnow() + timedelta(days=settings.refresh_token_days)
    stored = AuthSession(
        user_id=user.id, refresh_token_hash=hash_token(refresh), expires_at=expires
    )
    db.add(stored)
    db.flush()
    access = create_access_token(
        user.id, stored.id, secret=settings.jwt_key(), ttl_minutes=settings.access_token_minutes
    )
    response.set_cookie(
        "refresh_token",
        refresh,
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
        max_age=settings.refresh_token_days * 86400,
        path="/api/v1/auth",
    )
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "user": user_out(user),
    }


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (slug or "workspace")[:120]


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)
):
    settings = request.app.state.settings
    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).one_or_none() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "email already registered")
    user = User(
        name=payload.name.strip(), email=email, password_hash=hash_password(payload.password)
    )
    db.add(user)
    db.flush()
    result = _issue_session(db, settings, user, response)
    audit(db, action="auth.register", user_id=user.id, resource_type="user", resource_id=user.id)
    db.commit()
    return result


@router.post("/auth/login")
def login(
    payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)
):
    settings = request.app.state.settings
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "account is disabled")
    result = _issue_session(db, settings, user, response)
    audit(db, action="auth.login", user_id=user.id, resource_type="user", resource_id=user.id)
    db.commit()
    return result


@router.post("/auth/refresh")
def refresh(
    payload: RefreshRequest | None = None,
    request: Request = None,
    response: Response = None,
    db: Session = Depends(get_db),
):  # type: ignore[assignment]
    settings = request.app.state.settings
    token = (payload.refresh_token if payload else None) or request.cookies.get("refresh_token", "")
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "refresh token required")
    stored = (
        db.query(AuthSession)
        .filter(AuthSession.refresh_token_hash == hash_token(token))
        .one_or_none()
    )
    if stored is None or stored.expires_at.replace(tzinfo=None) < utcnow().replace(tzinfo=None):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "refresh token expired or revoked")
    if stored.revoked:
        # Multi-tab rotation race: another tab may have just rotated this
        # token (revoking it) moments ago. Accept the just-rotated token for
        # a short grace window instead of bouncing that tab to login.
        revoked_at = stored.updated_at.replace(tzinfo=None) if stored.updated_at else None
        if revoked_at is None or (utcnow().replace(tzinfo=None) - revoked_at).total_seconds() > 60:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "refresh token expired or revoked")
    user = db.get(User, stored.user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "user not found")
    stored.revoked = True  # rotation: old refresh token dies immediately
    result = _issue_session(db, settings, user, response)
    db.commit()
    return result


@router.post("/auth/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    if principal.session_id:
        stored = db.get(AuthSession, principal.session_id)
        if stored is not None:
            stored.revoked = True
    audit(
        db,
        action="auth.logout",
        user_id=principal.user_id,
        resource_type="user",
        resource_id=principal.user_id,
    )
    db.commit()
    response.delete_cookie("refresh_token", path="/api/v1/auth")
    return {"detail": "logged out"}


@router.get("/auth/me")
def me(principal: Principal = Depends(get_principal)):
    return user_out(principal.user)


@router.patch("/auth/me")
def update_me(
    payload: ProfileUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    if payload.name:
        principal.user.name = payload.name.strip()
    db.commit()
    db.refresh(principal.user)
    return user_out(principal.user)


@router.post("/auth/password-reset/request", status_code=status.HTTP_202_ACCEPTED)
def password_reset_request(
    payload: PasswordResetRequest, request: Request, db: Session = Depends(get_db)
):
    settings = request.app.state.settings
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).one_or_none()
    dev_token = None
    if user is not None:
        token = generate_reset_token()
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(token),
                expires_at=utcnow() + timedelta(hours=1),
            )
        )
        audit(
            db,
            action="auth.password_reset.requested",
            user_id=user.id,
            resource_type="user",
            resource_id=user.id,
        )
        db.commit()
        # Production deployments deliver the token over their mail channel;
        # it is only echoed back in non-production environments for local dev/tests.
        if not settings.is_production:
            dev_token = token
    return {
        "detail": "if the account exists, a reset token has been issued",
        "dev_reset_token": dev_token,
    }


@router.post("/auth/password-reset/confirm")
def password_reset_confirm(payload: PasswordResetConfirm, db: Session = Depends(get_db)):
    row = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == hash_token(payload.token))
        .one_or_none()
    )
    if (
        row is None
        or row.used
        or row.expires_at.replace(tzinfo=None) < utcnow().replace(tzinfo=None)
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid or expired reset token")
    user = db.get(User, row.user_id)
    if user is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid reset token")
    user.password_hash = hash_password(payload.new_password)
    row.used = True
    for session in (
        db.query(AuthSession)
        .filter(AuthSession.user_id == user.id, AuthSession.revoked.is_(False))
        .all()
    ):
        session.revoked = True
    audit(
        db,
        action="auth.password_reset.completed",
        user_id=user.id,
        resource_type="user",
        resource_id=user.id,
    )
    db.commit()
    return {"detail": "password updated; please log in again"}


# ---------------------------------------------------------------- workspaces

ws_router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@ws_router.post("", status_code=status.HTTP_201_CREATED)
def create_workspace(
    payload: WorkspaceCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_scope(principal, "admin")
    base_slug = _slugify(payload.name)
    slug = base_slug
    counter = 2
    while (
        db.query(Workspace)
        .filter(Workspace.owner_id == principal.user_id, Workspace.slug == slug)
        .one_or_none()
        is not None
    ):
        slug = f"{base_slug}-{counter}"
        counter += 1
    workspace = Workspace(name=payload.name.strip(), slug=slug, owner_id=principal.user_id)
    db.add(workspace)
    db.flush()
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=principal.user_id, role="owner"))
    seeded = None
    if payload.seed_mock_provider:
        seeded = seed_mock_workspace(db, workspace_id=workspace.id, user_id=principal.user_id)
    audit(
        db,
        action="workspace.created",
        user_id=principal.user_id,
        workspace_id=workspace.id,
        resource_type="workspace",
        resource_id=workspace.id,
    )
    db.commit()
    db.refresh(workspace)
    out = workspace_out(workspace)
    out["role"] = "owner"
    out["seeded_mock"] = seeded
    return out


@ws_router.get("")
def list_workspaces(db: Session = Depends(get_db), principal: Principal = Depends(get_principal)):
    rows = (
        db.query(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .filter(WorkspaceMember.user_id == principal.user_id)
        .all()
    )
    if principal.api_key is not None:
        ws = db.get(Workspace, principal.api_key.workspace_id)
        if ws is not None and all(w.id != ws.id for w, _r in rows):
            rows = [(ws, "viewer")]
    return [{"workspace": workspace_out(w), "role": role, **workspace_out(w)} for w, role in rows]


@ws_router.get("/{workspace_id}")
def get_workspace(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    role = require_workspace(db, principal, workspace_id, "viewer")
    workspace = db.get(Workspace, workspace_id)
    out = workspace_out(workspace)
    out["role"] = role
    return out


@ws_router.patch("/{workspace_id}")
def update_workspace(
    workspace_id: str,
    payload: WorkspaceUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    workspace = db.get(Workspace, workspace_id)
    if payload.name:
        workspace.name = payload.name.strip()
    audit(
        db,
        action="workspace.updated",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="workspace",
        resource_id=workspace_id,
    )
    db.commit()
    db.refresh(workspace)
    return workspace_out(workspace)


@ws_router.delete("/{workspace_id}")
def delete_workspace(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "owner")
    workspace = db.get(Workspace, workspace_id)
    audit(
        db,
        action="workspace.deleted",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="workspace",
        resource_id=workspace_id,
    )
    db.delete(workspace)
    db.commit()
    return {"detail": "workspace deleted"}


@ws_router.get("/{workspace_id}/members")
def list_members(
    workspace_id: str, db: Session = Depends(get_db), principal: Principal = Depends(get_principal)
):
    require_workspace(db, principal, workspace_id, "viewer")
    rows = db.query(WorkspaceMember).filter(WorkspaceMember.workspace_id == workspace_id).all()
    out = []
    for member in rows:
        out.append(member_out(member, db.get(User, member.user_id)))
    return out


@ws_router.post("/{workspace_id}/members", status_code=status.HTTP_201_CREATED)
def add_member(
    workspace_id: str,
    payload: MemberInvite,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    if payload.role == "owner":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "ownership transfer is not supported via invite"
        )
    user = db.query(User).filter(User.email == payload.email.strip().lower()).one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no registered user with that email")
    existing = (
        db.query(WorkspaceMember)
        .filter(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user.id)
        .one_or_none()
    )
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "user is already a member")
    member = WorkspaceMember(workspace_id=workspace_id, user_id=user.id, role=payload.role)
    db.add(member)
    audit(
        db,
        action="workspace.member.added",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="workspace_member",
        resource_id=member.id,
        metadata={"role": payload.role},
    )
    db.commit()
    db.refresh(member)
    return member_out(member, user)


@ws_router.patch("/{workspace_id}/members/{member_id}")
def update_member(
    workspace_id: str,
    member_id: str,
    payload: MemberRoleUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    member = db.get(WorkspaceMember, member_id)
    if member is None or member.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "member not found")
    if member.role == "owner":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "workspace owner role cannot be changed here"
        )
    member.role = payload.role
    audit(
        db,
        action="workspace.member.role_changed",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="workspace_member",
        resource_id=member.id,
        metadata={"role": payload.role},
    )
    db.commit()
    db.refresh(member)
    return member_out(member, db.get(User, member.user_id))


@ws_router.delete("/{workspace_id}/members/{member_id}")
def remove_member(
    workspace_id: str,
    member_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    require_workspace(db, principal, workspace_id, "admin")
    member = db.get(WorkspaceMember, member_id)
    if member is None or member.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "member not found")
    if member.role == "owner":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "workspace owner cannot be removed")
    db.delete(member)
    audit(
        db,
        action="workspace.member.removed",
        user_id=principal.user_id,
        workspace_id=workspace_id,
        resource_type="workspace_member",
        resource_id=member_id,
    )
    db.commit()
    return {"detail": "member removed"}
