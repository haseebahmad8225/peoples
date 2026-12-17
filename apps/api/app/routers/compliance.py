"""Compliance tracking router: items, policy acknowledgments, certifications, and expiry alerts."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.audit import record_audit
from app.core.database import get_db
from app.core.rbac import get_accessible_person_ids, get_current_user, require_roles
from app.models.core import Document, LifecycleStage, Person, PersonStatus, SystemRole, User
from app.models.onboarding import ComplianceItem, PersonComplianceRecord
from app.schemas.onboarding import (
    ComplianceCertifyRequest,
    ComplianceItemCreate,
    ComplianceItemOut,
    PersonComplianceRecordOut,
)
from app.services.onboarding.compliance_service import refresh_compliance_expiry_statuses

router = APIRouter(prefix="/compliance", tags=["Compliance"])


def _serialize_item(item: ComplianceItem) -> ComplianceItemOut:
    return ComplianceItemOut(
        id=item.id,
        code=item.code,
        title=item.title,
        item_type=item.item_type,
        policy_document_id=item.policy_document_id,
        policy_document_title=item.policy_document.title if item.policy_document else None,
        valid_for_days=item.valid_for_days,
        required_for_roles=item.required_for_roles or [],
        is_mandatory=item.is_mandatory,
    )


def _serialize_record(rec: PersonComplianceRecord) -> PersonComplianceRecordOut:
    today = date.today()
    days_left = (rec.expires_at - today).days if rec.expires_at else None
    item = rec.compliance_item
    return PersonComplianceRecordOut(
        id=rec.id,
        person_id=rec.person_id,
        person_name=rec.person.full_name if rec.person else "",
        compliance_item_id=rec.compliance_item_id,
        item_code=item.code if item else "",
        item_title=item.title if item else "",
        item_type=item.item_type if item else "",
        policy_document_id=item.policy_document_id if item else None,
        policy_document_title=item.policy_document.title if item and item.policy_document else None,
        status=rec.status,
        acknowledged_at=rec.acknowledged_at,
        issued_at=rec.issued_at,
        expires_at=rec.expires_at,
        days_until_expiry=days_left,
        evidence_document_id=rec.evidence_document_id,
        evidence_document_title=rec.evidence_document.title if rec.evidence_document else None,
    )


@router.get("/items", response_model=list[ComplianceItemOut])
def list_compliance_items(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ComplianceItemOut]:
    items = db.scalars(
        select(ComplianceItem).options(selectinload(ComplianceItem.policy_document)).order_by(ComplianceItem.code.asc())
    ).all()
    return [_serialize_item(i) for i in items]


@router.post("/items", response_model=ComplianceItemOut, status_code=status.HTTP_201_CREATED)
def create_compliance_item(
    payload: ComplianceItemCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> ComplianceItemOut:
    item = ComplianceItem(**payload.model_dump())
    db.add(item)
    db.flush()

    # Auto-assign mandatory items to active employees
    if item.is_mandatory:
        employees = db.scalars(
            select(Person).where(Person.lifecycle_stage == LifecycleStage.EMPLOYEE.value, Person.status == PersonStatus.ACTIVE.value)
        ).all()
        for emp in employees:
            db.add(PersonComplianceRecord(person_id=emp.id, compliance_item_id=item.id, status="pending"))

    record_audit(
        db,
        action="CREATE",
        resource_type="compliance_item",
        resource_id=item.id,
        actor=current_user,
        diff={"code": item.code, "title": item.title, "item_type": item.item_type},
        request=request,
    )
    db.commit()
    db.refresh(item)
    return _serialize_item(item)


@router.get("/records", response_model=list[PersonComplianceRecordOut])
def list_compliance_records(
    rec_status: str | None = Query(default=None, alias="status"),
    person_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PersonComplianceRecordOut]:
    # Ensure expiry statuses are always fresh
    refresh_compliance_expiry_statuses(db)
    db.commit()

    stmt = select(PersonComplianceRecord).options(
        selectinload(PersonComplianceRecord.person),
        selectinload(PersonComplianceRecord.compliance_item).selectinload(ComplianceItem.policy_document),
        selectinload(PersonComplianceRecord.evidence_document),
    )

    accessible = get_accessible_person_ids(db, current_user)
    if accessible is not None:
        stmt = stmt.where(PersonComplianceRecord.person_id.in_(accessible))

    if person_id:
        if accessible is not None and person_id not in accessible:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})
        stmt = stmt.where(PersonComplianceRecord.person_id == person_id)
    if rec_status:
        stmt = stmt.where(PersonComplianceRecord.status == rec_status)

    rows = db.scalars(stmt.order_by(PersonComplianceRecord.expires_at.asc().nulls_last(), PersonComplianceRecord.created_at.desc())).all()
    return [_serialize_record(r) for r in rows]


@router.post("/records/{record_id}/acknowledge", response_model=PersonComplianceRecordOut)
def acknowledge_policy(
    record_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PersonComplianceRecordOut:
    rec = db.scalar(
        select(PersonComplianceRecord)
        .options(
            selectinload(PersonComplianceRecord.person),
            selectinload(PersonComplianceRecord.compliance_item).selectinload(ComplianceItem.policy_document),
            selectinload(PersonComplianceRecord.evidence_document),
        )
        .where(PersonComplianceRecord.id == record_id)
    )
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Compliance record not found."})

    is_hr_admin = current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value)
    if not is_hr_admin and rec.person_id != current_user.person_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Cannot acknowledge compliance for another person."})

    now = datetime.now(timezone.utc)
    rec.status = "acknowledged"
    rec.acknowledged_at = now
    if rec.compliance_item and rec.compliance_item.valid_for_days:
        rec.expires_at = date.today() + timedelta(days=rec.compliance_item.valid_for_days)

    record_audit(
        db,
        action="UPDATE",
        resource_type="compliance_acknowledgment",
        resource_id=rec.id,
        actor=current_user,
        target_person_id=rec.person_id,
        diff={"item_code": rec.compliance_item.code if rec.compliance_item else "", "status": "acknowledged"},
        request=request,
    )
    db.commit()
    return _serialize_record(rec)


@router.post("/records/{record_id}/certify", response_model=PersonComplianceRecordOut)
def certify_compliance_record(
    record_id: uuid.UUID,
    payload: ComplianceCertifyRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PersonComplianceRecordOut:
    rec = db.scalar(
        select(PersonComplianceRecord)
        .options(
            selectinload(PersonComplianceRecord.person),
            selectinload(PersonComplianceRecord.compliance_item).selectinload(ComplianceItem.policy_document),
            selectinload(PersonComplianceRecord.evidence_document),
        )
        .where(PersonComplianceRecord.id == record_id)
    )
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Compliance record not found."})

    is_hr_admin = current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value)
    if not is_hr_admin and rec.person_id != current_user.person_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Cannot certify compliance for another person."})

    if payload.evidence_document_id:
        doc = db.get(Document, payload.evidence_document_id)
        if doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Evidence document not found."})
        rec.evidence_document_id = doc.id
        rec.evidence_document = doc

    rec.issued_at = payload.issued_at
    if payload.expires_at:
        rec.expires_at = payload.expires_at
    elif rec.compliance_item and rec.compliance_item.valid_for_days:
        rec.expires_at = payload.issued_at + timedelta(days=rec.compliance_item.valid_for_days)
    rec.status = "certified"
    refresh_compliance_expiry_statuses(db)

    record_audit(
        db,
        action="UPDATE",
        resource_type="compliance_certification",
        resource_id=rec.id,
        actor=current_user,
        target_person_id=rec.person_id,
        diff={
            "item_code": rec.compliance_item.code if rec.compliance_item else "",
            "issued_at": rec.issued_at.isoformat(),
            "expires_at": rec.expires_at.isoformat() if rec.expires_at else None,
            "status": rec.status,
        },
        request=request,
    )
    db.commit()
    return _serialize_record(rec)


@router.get("/alerts", response_model=list[PersonComplianceRecordOut])
def list_compliance_alerts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PersonComplianceRecordOut]:
    refresh_compliance_expiry_statuses(db)
    db.commit()

    stmt = (
        select(PersonComplianceRecord)
        .options(
            selectinload(PersonComplianceRecord.person),
            selectinload(PersonComplianceRecord.compliance_item).selectinload(ComplianceItem.policy_document),
            selectinload(PersonComplianceRecord.evidence_document),
        )
        .where(PersonComplianceRecord.status.in_(("expiring_soon", "expired")))
    )
    accessible = get_accessible_person_ids(db, current_user)
    if accessible is not None:
        stmt = stmt.where(PersonComplianceRecord.person_id.in_(accessible))

    rows = db.scalars(stmt.order_by(PersonComplianceRecord.expires_at.asc())).all()
    return [_serialize_record(r) for r in rows]


@router.post("/scan-expiry")
def run_compliance_expiry_scan(
    _current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> dict:
    summary = refresh_compliance_expiry_statuses(db)
    db.commit()
    return summary
