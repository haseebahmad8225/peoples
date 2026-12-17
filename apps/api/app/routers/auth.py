"""Authentication endpoints: register, login, token refresh rotation, logout, and /me."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.crypto import compute_blind_index
from app.core.database import get_db
from app.core.rbac import get_current_user, get_role_permissions
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.models.core import LifecycleStage, Person, RefreshToken, SystemRole, User
from app.schemas.core import LoginRequest, RefreshRequest, RegisterRequest, TokenResponse, UserSummary

router = APIRouter(prefix="/auth", tags=["Auth"])


def _build_user_summary(user: User) -> UserSummary:
    person = user.person
    return UserSummary(
        id=user.id,
        person_id=user.person_id,
        email=user.email,
        system_role=user.system_role,
        first_name=person.first_name if person else "",
        last_name=person.last_name if person else "",
        lifecycle_stage=person.lifecycle_stage if person else LifecycleStage.CANDIDATE.value,
        permissions=get_role_permissions(user.system_role),
    )


def _issue_tokens(db: Session, user: User) -> TokenResponse:
    access_token = create_access_token(user.id, user.person_id, user.system_role)
    raw_refresh, token_hash, expires_at = generate_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=token_hash, expires_at=expires_at))
    db.flush()
    return TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        user=_build_user_summary(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    # Public self-registration is strictly restricted to the Candidate role
    if payload.system_role != SystemRole.CANDIDATE.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN_ROLE", "message": "Public registration is restricted to candidate accounts."},
        )

    existing = db.scalar(select(User).where(User.email == payload.email.lower()))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "EMAIL_EXISTS", "message": "An account with this email already exists."},
        )

    person = Person(
        lifecycle_stage=LifecycleStage.CANDIDATE.value,
        first_name=payload.first_name,
        last_name=payload.last_name,
        personal_email_enc=payload.email.lower(),
        personal_email_hash=compute_blind_index(payload.email.lower()),
    )
    db.add(person)
    db.flush()

    user = User(
        person_id=person.id,
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        system_role=SystemRole.CANDIDATE.value,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.flush()

    record_audit(
        db,
        action="CREATE",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        target_person_id=person.id,
        diff={"system_role": user.system_role, "lifecycle_stage": person.lifecycle_stage},
        request=request,
    )
    tokens = _issue_tokens(db, user)
    db.commit()
    return tokens


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password."},
        )

    user.last_login_at = datetime.now(timezone.utc)
    record_audit(
        db,
        action="LOGIN",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        target_person_id=user.person_id,
        diff={"event": "password_login"},
        request=request,
    )
    tokens = _issue_tokens(db, user)
    db.commit()
    return tokens


@router.post("/refresh", response_model=TokenResponse)
def refresh_tokens(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    token_hash = hash_refresh_token(payload.refresh_token)
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    now = datetime.now(timezone.utc)
    if stored is None or stored.revoked_at is not None or stored.expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_REFRESH_TOKEN", "message": "Refresh token is invalid, revoked, or expired."},
        )

    user = db.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "USER_INACTIVE", "message": "User account is inactive."},
        )

    # Rotate refresh token
    stored.revoked_at = now
    tokens = _issue_tokens(db, user)
    db.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    payload: RefreshRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    token_hash = hash_refresh_token(payload.refresh_token)
    stored = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash, RefreshToken.user_id == current_user.id)
    )
    if stored is not None and stored.revoked_at is None:
        stored.revoked_at = datetime.now(timezone.utc)
    record_audit(
        db,
        action="LOGOUT",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
        target_person_id=current_user.person_id,
        request=request,
    )
    db.commit()


@router.get("/me", response_model=UserSummary)
def me(current_user: User = Depends(get_current_user)) -> UserSummary:
    return _build_user_summary(current_user)
