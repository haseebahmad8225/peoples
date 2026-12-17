"""GDPR export/erasure fulfillment and automated data retention sweeps."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.models.core import (
    AuditLog,
    Document,
    LifecycleStage,
    Person,
    PersonSkill,
    PersonStatus,
    PrivacyRequest,
    RetentionPolicy,
    User,
)
from app.services.core.storage import delete_blob, save_blob


def execute_privacy_request(
    db: Session,
    *,
    request_id: uuid.UUID,
    approver_user_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    req = db.get(PrivacyRequest, request_id)
    if req is None:
        raise ValueError(f"PrivacyRequest {request_id} not found")
    if req.status == "completed":
        return {"request_id": str(req.id), "status": "completed", "already_completed": True}

    person = db.get(Person, req.person_id)
    if person is None:
        raise ValueError(f"Person {req.person_id} not found")

    approver = db.get(User, approver_user_id) if approver_user_id else None
    req.approved_by_user_id = approver.id if approver else req.approved_by_user_id
    req.status = "processing"
    db.flush()

    if req.request_type == "export":
        export_doc = _build_gdpr_export(db, person=person, approver=approver, request_id=req.id)
        req.export_document_id = export_doc.id
        req.status = "completed"
        req.completed_at = datetime.now(timezone.utc)
        record_audit(
            db,
            action="EXPORT",
            resource_type="privacy_request",
            resource_id=req.id,
            actor=approver,
            target_person_id=person.id,
            diff={"request_type": "export", "export_document_id": str(export_doc.id)},
        )
        return {"request_id": str(req.id), "status": "completed", "export_document_id": str(export_doc.id)}

    if req.request_type == "delete":
        _anonymize_person(db, person=person, actor=approver, reason=f"GDPR erasure request {req.id}")
        req.status = "completed"
        req.completed_at = datetime.now(timezone.utc)
        return {"request_id": str(req.id), "status": "completed", "anonymized": True}

    raise ValueError(f"Unsupported request_type: {req.request_type}")


def _build_gdpr_export(
    db: Session,
    *,
    person: Person,
    approver: User | None,
    request_id: uuid.UUID,
) -> Document:
    skills = db.scalars(select(PersonSkill).where(PersonSkill.person_id == person.id)).all()
    docs = db.scalars(select(Document).where(Document.owner_person_id == person.id)).all()
    audits = db.scalars(
        select(AuditLog).where(AuditLog.target_person_id == person.id).order_by(AuditLog.id.asc())
    ).all()

    bundle = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "privacy_request_id": str(request_id),
        "person": {
            "id": str(person.id),
            "lifecycle_stage": person.lifecycle_stage,
            "status": person.status,
            "first_name": person.first_name,
            "last_name": person.last_name,
            "work_email": person.work_email,
            "personal_email": person.personal_email_enc,
            "phone": person.phone_enc,
            "home_address": person.home_address_enc,
            "date_of_birth": person.date_of_birth_enc,
            "national_id": person.national_id_enc,
            "bank_details": person.bank_details_enc,
            "emergency_contact": person.emergency_contact_enc,
            "compensation": person.compensation_enc,
            "hire_date": person.hire_date.isoformat() if person.hire_date else None,
            "termination_date": person.termination_date.isoformat() if person.termination_date else None,
        },
        "skills": [
            {"skill": ps.skill.name if ps.skill else str(ps.skill_id), "proficiency_level": ps.proficiency_level}
            for ps in skills
        ],
        "documents": [
            {
                "id": str(d.id),
                "category": d.category,
                "title": d.title,
                "mime_type": d.mime_type,
                "sha256_checksum": d.sha256_checksum,
                "created_at": d.created_at.isoformat(),
            }
            for d in docs
        ],
        "audit_trail_summary": [
            {
                "id": a.id,
                "occurred_at": a.occurred_at.isoformat(),
                "action": a.action,
                "resource_type": a.resource_type,
                "actor_role": a.actor_role,
            }
            for a in audits
        ],
    }
    raw_bytes = json.dumps(bundle, indent=2).encode("utf-8")
    storage_key, checksum, size_bytes = save_blob(raw_bytes, encrypt=True)

    export_doc = Document(
        owner_person_id=person.id,
        category="gdpr_export",
        title=f"GDPR_Export_{person.id.hex[:8]}.json",
        storage_key=storage_key,
        mime_type="application/json",
        size_bytes=size_bytes,
        sha256_checksum=checksum,
        is_encrypted=True,
        uploaded_by_user_id=approver.id if approver else None,
    )
    db.add(export_doc)
    db.flush()
    return export_doc


def _anonymize_person(db: Session, *, person: Person, actor: User | None, reason: str) -> None:
    """Cryptographic erasure & PII scrubbing while preserving immutable audit trail integrity."""
    short_id = person.id.hex[:8]
    person.first_name = "Anonymized"
    person.last_name = f"Record-{short_id}"
    person.work_email = None
    person.personal_email_enc = None
    person.personal_email_hash = None
    person.phone_enc = None
    person.home_address_enc = None
    person.date_of_birth_enc = None
    person.national_id_enc = None
    person.national_id_hash = None
    person.bank_details_enc = None
    person.emergency_contact_enc = None
    person.compensation_enc = None
    person.status = PersonStatus.ANONYMIZED.value
    person.anonymized_at = datetime.now(timezone.utc)

    # Deactivate and scrub user login email so auth can never be reused
    if person.user is not None:
        person.user.is_active = False
        person.user.email = f"anonymized-{short_id}@redacted.peopleos.local"

    # Purge personal document blobs (retain company-wide hr_policy documents untouched)
    personal_docs = db.scalars(
        select(Document).where(Document.owner_person_id == person.id, Document.category != "hr_policy")
    ).all()
    for doc in personal_docs:
        delete_blob(doc.storage_key)
        db.delete(doc)

    record_audit(
        db,
        action="DELETE",
        resource_type="person",
        resource_id=person.id,
        actor=actor,
        target_person_id=person.id,
        diff={"operation": "gdpr_anonymize", "reason": reason, "personal_docs_purged": len(personal_docs)},
    )


def run_retention_sweep(db: Session, *, actor: User | None = None) -> dict[str, Any]:
    """Apply active data retention rules to expired archived/alumni people and documents."""
    now = datetime.now(timezone.utc)
    policies = db.scalars(select(RetentionPolicy).where(RetentionPolicy.is_active.is_(True))).all()
    anonymized_people = 0
    purged_docs = 0

    for policy in policies:
        cutoff = now - timedelta(days=policy.retention_days)
        if policy.entity_type == "person" and policy.lifecycle_stage in (
            LifecycleStage.ARCHIVED.value,
            LifecycleStage.ALUMNI.value,
        ):
            candidates = db.scalars(
                select(Person).where(
                    Person.lifecycle_stage == policy.lifecycle_stage,
                    Person.status != PersonStatus.ANONYMIZED.value,
                    Person.updated_at <= cutoff,
                )
            ).all()
            for person in candidates:
                _anonymize_person(
                    db,
                    person=person,
                    actor=actor,
                    reason=f"Retention policy expired ({policy.retention_days}d for {policy.lifecycle_stage})",
                )
                anonymized_people += 1

    # Also purge any documents past their explicit retention_until date
    today = now.date()
    expired_docs = db.scalars(
        select(Document).where(Document.retention_until.is_not(None), Document.retention_until < today)
    ).all()
    for doc in expired_docs:
        delete_blob(doc.storage_key)
        db.delete(doc)
        purged_docs += 1

    record_audit(
        db,
        action="DELETE",
        resource_type="retention_sweep",
        resource_id=now.date().isoformat(),
        actor=actor,
        diff={"anonymized_people": anonymized_people, "purged_docs": purged_docs},
    )
    return {"anonymized_people": anonymized_people, "purged_docs": purged_docs, "ran_at": now.isoformat()}
