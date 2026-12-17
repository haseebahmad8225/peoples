"""Data retention policies and GDPR-style export/delete privacy endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.database import get_db
from app.core.rbac import get_current_user, require_roles
from app.models.core import Document, Person, PrivacyRequest, RetentionPolicy, SystemRole, User
from app.schemas.core import PrivacyRequestCreate, PrivacyRequestOut, RetentionPolicyIn, RetentionPolicyOut
from app.services.core.privacy_service import execute_privacy_request, run_retention_sweep
from app.services.core.storage import read_blob

router = APIRouter(prefix="/privacy", tags=["Privacy & GDPR"])


def _serialize_privacy_request(db: Session, req: PrivacyRequest) -> PrivacyRequestOut:
    person = db.get(Person, req.person_id)
    return PrivacyRequestOut(
        id=req.id,
        person_id=req.person_id,
        person_name=person.full_name if person else None,
        request_type=req.request_type,
        status=req.status,
        requested_by_user_id=req.requested_by_user_id,
        approved_by_user_id=req.approved_by_user_id,
        export_document_id=req.export_document_id,
        notes=req.notes,
        created_at=req.created_at,
        completed_at=req.completed_at,
    )


@router.get("/retention-policies", response_model=list[RetentionPolicyOut])
def list_retention_policies(
    _current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> list[RetentionPolicyOut]:
    policies = db.scalars(select(RetentionPolicy).order_by(RetentionPolicy.entity_type.asc())).all()
    return [
        RetentionPolicyOut(
            id=p.id,
            entity_type=p.entity_type,
            lifecycle_stage=p.lifecycle_stage,
            retention_days=p.retention_days,
            action=p.action,
            is_active=p.is_active,
            updated_at=p.updated_at,
        )
        for p in policies
    ]


@router.put("/retention-policies", response_model=RetentionPolicyOut)
def upsert_retention_policy(
    payload: RetentionPolicyIn,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> RetentionPolicyOut:
    existing = db.scalar(
        select(RetentionPolicy).where(
            RetentionPolicy.entity_type == payload.entity_type,
            RetentionPolicy.lifecycle_stage == payload.lifecycle_stage,
        )
    )
    if existing is None:
        existing = RetentionPolicy(**payload.model_dump())
        db.add(existing)
        action = "CREATE"
    else:
        existing.retention_days = payload.retention_days
        existing.action = payload.action
        existing.is_active = payload.is_active
        action = "UPDATE"
    db.flush()
    record_audit(
        db,
        action=action,
        resource_type="retention_policy",
        resource_id=existing.id,
        actor=current_user,
        diff=payload.model_dump(),
        request=request,
    )
    db.commit()
    db.refresh(existing)
    return RetentionPolicyOut(
        id=existing.id,
        entity_type=existing.entity_type,
        lifecycle_stage=existing.lifecycle_stage,
        retention_days=existing.retention_days,
        action=existing.action,
        is_active=existing.is_active,
        updated_at=existing.updated_at,
    )


@router.post("/retention/run")
def trigger_retention_sweep(
    current_user: User = Depends(require_roles(SystemRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict:
    summary = run_retention_sweep(db, actor=current_user)
    db.commit()
    return summary


@router.post("/requests", response_model=PrivacyRequestOut, status_code=status.HTTP_201_CREATED)
def create_privacy_request(
    payload: PrivacyRequestCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PrivacyRequestOut:
    is_hr_admin = current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value)
    target_person_id = payload.person_id or current_user.person_id
    if target_person_id != current_user.person_id and not is_hr_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN_PRIVACY_REQUEST", "message": "You may only submit privacy requests for yourself."},
        )

    req = PrivacyRequest(
        person_id=target_person_id,
        request_type=payload.request_type,
        status="pending",
        requested_by_user_id=current_user.id,
        notes=payload.notes,
    )
    db.add(req)
    db.flush()
    record_audit(
        db,
        action="CREATE",
        resource_type="privacy_request",
        resource_id=req.id,
        actor=current_user,
        target_person_id=target_person_id,
        diff={"request_type": req.request_type},
        request=request,
    )
    db.commit()
    db.refresh(req)
    return _serialize_privacy_request(db, req)


@router.get("/requests", response_model=list[PrivacyRequestOut])
def list_privacy_requests(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PrivacyRequestOut]:
    stmt = select(PrivacyRequest)
    if current_user.system_role not in (SystemRole.ADMIN.value, SystemRole.HR.value):
        stmt = stmt.where(PrivacyRequest.person_id == current_user.person_id)
    rows = db.scalars(stmt.order_by(PrivacyRequest.created_at.desc())).all()
    return [_serialize_privacy_request(db, r) for r in rows]


@router.post("/requests/{request_id}/approve", response_model=PrivacyRequestOut)
def approve_privacy_request(
    request_id: uuid.UUID,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> PrivacyRequestOut:
    req = db.get(PrivacyRequest, request_id)
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Privacy request not found."})
    execute_privacy_request(db, request_id=req.id, approver_user_id=current_user.id)
    db.commit()
    db.refresh(req)
    return _serialize_privacy_request(db, req)


@router.get("/requests/{request_id}/download")
def download_privacy_export(
    request_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    req = db.get(PrivacyRequest, request_id)
    if req is None or req.export_document_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "EXPORT_NOT_READY", "message": "GDPR export not found or not yet completed."})
    is_hr_admin = current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value)
    if not is_hr_admin and req.person_id != current_user.person_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_EXPORT", "message": "Access denied."})

    doc = db.get(Document, req.export_document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Export document missing."})

    content = read_blob(doc.storage_key, encrypted=doc.is_encrypted)
    record_audit(
        db,
        action="EXPORT",
        resource_type="privacy_export_download",
        resource_id=req.id,
        actor=current_user,
        target_person_id=req.person_id,
        diff={"document_id": str(doc.id)},
        request=request,
    )
    db.commit()
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{doc.title}"'},
    )
