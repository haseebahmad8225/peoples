"""Offer-to-e-signature and human-confirmed hire transition router."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.audit import record_audit
from app.core.database import get_db
from app.core.rbac import get_current_user, get_manager_report_ids, require_roles
from app.models.core import LifecycleStage, Person, PersonStatus, SystemRole, User
from app.models.onboarding import Offer
from app.schemas.onboarding import (
    OfferConfirmHireRequest,
    OfferCreate,
    OfferDeclineRequest,
    OfferOut,
    OfferSignRequest,
)
from app.services.onboarding.offer_service import generate_offer_letter_document, spawn_onboarding_for_hire

router = APIRouter(prefix="/offers", tags=["Offers & E-Signature"])


def _load_offer(db: Session, offer_id: uuid.UUID) -> Offer | None:
    return db.scalar(
        select(Offer)
        .options(
            selectinload(Offer.person).selectinload(Person.user),
            selectinload(Offer.role),
            selectinload(Offer.department),
            selectinload(Offer.team),
            selectinload(Offer.manager),
            selectinload(Offer.offer_letter_document),
        )
        .where(Offer.id == offer_id)
    )


def _serialize_offer(offer: Offer) -> OfferOut:
    doc = offer.offer_letter_document
    return OfferOut(
        id=offer.id,
        application_id=offer.application_id,
        person_id=offer.person_id,
        person_name=offer.person.full_name if offer.person else "",
        person_stage=offer.person.lifecycle_stage if offer.person else "",
        role_id=offer.role_id,
        role_title=offer.role.title if offer.role else "",
        department_id=offer.department_id,
        department_name=offer.department.name if offer.department else "",
        team_id=offer.team_id,
        team_name=offer.team.name if offer.team else None,
        manager_id=offer.manager_id,
        manager_name=offer.manager.full_name if offer.manager else None,
        compensation=offer.compensation_enc,
        start_date=offer.start_date,
        offer_letter_document_id=offer.offer_letter_document_id,
        offer_letter_sha256=doc.sha256_checksum if doc else None,
        offer_letter_preview=doc.extracted_text if doc else None,
        status=offer.status,
        sent_at=offer.sent_at,
        expires_at=offer.expires_at,
        signed_at=offer.signed_at,
        confirmed_at=offer.confirmed_at,
        signature_payload=offer.signature_payload,
        decline_reason=offer.decline_reason,
        created_at=offer.created_at,
    )


@router.get("", response_model=list[OfferOut])
def list_offers(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OfferOut]:
    stmt = select(Offer).options(
        selectinload(Offer.person),
        selectinload(Offer.role),
        selectinload(Offer.department),
        selectinload(Offer.team),
        selectinload(Offer.manager),
        selectinload(Offer.offer_letter_document),
    )

    if current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value):
        pass
    elif current_user.system_role == SystemRole.MANAGER.value:
        report_ids = get_manager_report_ids(db, current_user.person_id)
        stmt = stmt.where(
            or_(
                Offer.manager_id == current_user.person_id,
                Offer.person_id.in_(report_ids),
            )
        )
    else:
        # Candidates & employees strictly see only their own offers
        stmt = stmt.where(Offer.person_id == current_user.person_id)

    offers = db.scalars(stmt.order_by(Offer.created_at.desc())).all()
    return [_serialize_offer(o) for o in offers]


@router.post("", response_model=OfferOut, status_code=status.HTTP_201_CREATED)
def create_offer(
    payload: OfferCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> OfferOut:
    person = db.get(Person, payload.person_id)
    if person is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Person not found."})

    offer = Offer(
        application_id=payload.application_id,
        person_id=payload.person_id,
        role_id=payload.role_id,
        department_id=payload.department_id,
        team_id=payload.team_id,
        manager_id=payload.manager_id,
        compensation_enc=payload.compensation,
        start_date=payload.start_date,
        status="draft",
        expires_at=datetime.now(timezone.utc) + timedelta(days=payload.expires_days),
    )
    db.add(offer)
    db.flush()

    record_audit(
        db,
        action="CREATE",
        resource_type="offer",
        resource_id=offer.id,
        actor=current_user,
        target_person_id=offer.person_id,
        diff={"role_id": str(offer.role_id), "start_date": offer.start_date.isoformat(), "compensation": "[ENCRYPTED_REDACTED]"},
        request=request,
    )
    db.commit()
    loaded = _load_offer(db, offer.id)
    assert loaded is not None
    return _serialize_offer(loaded)


@router.post("/{offer_id}/approve", response_model=OfferOut)
def approve_offer(
    offer_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> OfferOut:
    offer = _load_offer(db, offer_id)
    if offer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Offer not found."})
    if offer.status != "draft":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": "INVALID_OFFER_STATE", "message": f"Only draft offers can be approved (current: {offer.status})."})

    offer.status = "approved"
    offer.approved_by_user_id = current_user.id
    record_audit(
        db,
        action="DECISION",
        resource_type="offer",
        resource_id=offer.id,
        actor=current_user,
        target_person_id=offer.person_id,
        diff={"decision": "offer_approved", "human_decision": True},
        request=request,
    )
    db.commit()
    return _serialize_offer(offer)


@router.post("/{offer_id}/send", response_model=OfferOut)
def send_offer(
    offer_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> OfferOut:
    offer = _load_offer(db, offer_id)
    if offer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Offer not found."})
    if offer.status != "approved":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "OFFER_NOT_APPROVED", "message": "Offer must be approved by a human HR/Admin reviewer before sending."},
        )

    doc = generate_offer_letter_document(db, offer=offer, actor=current_user)
    offer.offer_letter_document_id = doc.id
    offer.offer_letter_document = doc
    offer.status = "sent"
    offer.sent_at = datetime.now(timezone.utc)
    if offer.expires_at is None:
        offer.expires_at = offer.sent_at + timedelta(days=14)

    record_audit(
        db,
        action="UPDATE",
        resource_type="offer",
        resource_id=offer.id,
        actor=current_user,
        target_person_id=offer.person_id,
        diff={"status": "sent", "offer_letter_document_id": str(doc.id), "document_sha256": doc.sha256_checksum},
        request=request,
    )
    db.commit()
    return _serialize_offer(offer)


@router.post("/{offer_id}/sign", response_model=OfferOut)
def sign_offer(
    offer_id: uuid.UUID,
    payload: OfferSignRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OfferOut:
    """Candidate auditable e-signature capturing typed consent, IP, UA, timestamp, and document SHA-256."""
    offer = _load_offer(db, offer_id)
    if offer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Offer not found."})
    if offer.person_id != current_user.person_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN_SIGNER", "message": "Only the named recipient may e-sign this offer."},
        )
    if offer.status != "sent":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "OFFER_NOT_SIGNABLE", "message": f"Offer cannot be signed in '{offer.status}' state."},
        )
    if not payload.accepted_terms:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "CONSENT_REQUIRED", "message": "You must explicitly accept the offer terms to e-sign."},
        )

    now = datetime.now(timezone.utc)
    doc_sha = offer.offer_letter_document.sha256_checksum if offer.offer_letter_document else None
    offer.status = "signed"
    offer.signed_at = now
    offer.signature_payload = {
        "typed_full_name": payload.typed_full_name.strip(),
        "accepted_terms": True,
        "signed_at": now.isoformat(),
        "signer_ip": request.client.host if request.client else None,
        "user_agent": (request.headers.get("user-agent") or "")[:255],
        "document_sha256": doc_sha,
    }

    record_audit(
        db,
        action="DECISION",
        resource_type="offer_esignature",
        resource_id=offer.id,
        actor=current_user,
        target_person_id=offer.person_id,
        diff={"typed_full_name": payload.typed_full_name.strip(), "document_sha256": doc_sha},
        request=request,
    )
    db.commit()
    return _serialize_offer(offer)


@router.post("/{offer_id}/confirm-hire", response_model=OfferOut)
def confirm_hire(
    offer_id: uuid.UUID,
    payload: OfferConfirmHireRequest,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> OfferOut:
    """Human HR confirmation gate: transitions Candidate -> Employee and spawns role onboarding checklist."""
    offer = _load_offer(db, offer_id)
    if offer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Offer not found."})
    if offer.status != "signed":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "OFFER_NOT_SIGNED", "message": "Only e-signed offers can be confirmed for hire."},
        )

    person = offer.person
    previous_stage = person.lifecycle_stage
    person.lifecycle_stage = LifecycleStage.EMPLOYEE.value
    person.status = PersonStatus.ACTIVE.value
    person.role_id = offer.role_id
    person.department_id = offer.department_id
    person.team_id = offer.team_id
    person.manager_id = offer.manager_id
    person.hire_date = offer.start_date
    person.compensation_enc = offer.compensation_enc
    if not person.work_email:
        slug = f"{person.first_name}.{person.last_name}".lower().replace(" ", "")
        person.work_email = f"{slug}@peopleos.io"
    if person.user and person.user.system_role == SystemRole.CANDIDATE.value:
        person.user.system_role = SystemRole.EMPLOYEE.value

    offer.status = "hired"
    offer.confirmed_by_user_id = current_user.id
    offer.confirmed_at = datetime.now(timezone.utc)

    tasks, compliance_recs = spawn_onboarding_for_hire(db, person=person, offer=offer, hr_actor=current_user)

    record_audit(
        db,
        action="DECISION",
        resource_type="offer_confirm_hire",
        resource_id=offer.id,
        actor=current_user,
        target_person_id=person.id,
        diff={
            "from_stage": previous_stage,
            "to_stage": person.lifecycle_stage,
            "decision_reason": payload.decision_reason,
            "human_decision": True,
            "onboarding_tasks_created": len(tasks),
            "compliance_records_assigned": len(compliance_recs),
        },
        request=request,
    )
    db.commit()
    return _serialize_offer(offer)


@router.post("/{offer_id}/decline", response_model=OfferOut)
def decline_offer(
    offer_id: uuid.UUID,
    payload: OfferDeclineRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OfferOut:
    offer = _load_offer(db, offer_id)
    if offer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Offer not found."})
    if offer.person_id != current_user.person_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN", "message": "Only the recipient may decline this offer."})
    if offer.status != "sent":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": "INVALID_OFFER_STATE", "message": "Only sent offers can be declined."})

    offer.status = "declined"
    offer.decline_reason = payload.reason
    record_audit(
        db,
        action="DECISION",
        resource_type="offer",
        resource_id=offer.id,
        actor=current_user,
        target_person_id=offer.person_id,
        diff={"status": "declined"},
        request=request,
    )
    db.commit()
    return _serialize_offer(offer)
