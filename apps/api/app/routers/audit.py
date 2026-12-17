"""Immutable audit log viewer and cryptographic hash-chain verification endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import verify_audit_chain
from app.core.database import get_db
from app.core.rbac import require_roles
from app.models.core import AuditLog, SystemRole, User
from app.schemas.core import AuditLogOut, AuditVerifyResponse, PaginatedAuditLogs

router = APIRouter(prefix="/audit-logs", tags=["Audit Log"])


@router.get("", response_model=PaginatedAuditLogs)
def list_audit_logs(
    action: str | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    actor_user_id: uuid.UUID | None = Query(default=None),
    target_person_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    _current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> PaginatedAuditLogs:
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action.upper())
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type)
    if actor_user_id:
        stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
    if target_person_id:
        stmt = stmt.where(AuditLog.target_person_id == target_person_id)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(AuditLog.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()

    return PaginatedAuditLogs(
        items=[
            AuditLogOut(
                id=r.id,
                occurred_at=r.occurred_at,
                actor_user_id=r.actor_user_id,
                actor_role=r.actor_role,
                action=r.action,
                resource_type=r.resource_type,
                resource_id=r.resource_id,
                target_person_id=r.target_person_id,
                ip_address=r.ip_address,
                request_id=r.request_id,
                diff_redacted=r.diff_redacted,
                prev_hash=r.prev_hash,
                entry_hash=r.entry_hash,
            )
            for r in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/verify", response_model=AuditVerifyResponse)
def verify_chain(
    _current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> AuditVerifyResponse:
    result = verify_audit_chain(db)
    return AuditVerifyResponse(**result)
