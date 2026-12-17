"""Offer letter generation and role-templated onboarding checklist instantiation."""

from __future__ import annotations

from datetime import date, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.core import Document, Person, User
from app.models.onboarding import (
    ChecklistTemplate,
    ComplianceItem,
    Offer,
    OnboardingTask,
    PersonComplianceRecord,
)
from app.services.core.storage import save_blob


def generate_offer_letter_document(db: Session, *, offer: Offer, actor: User | None) -> Document:
    """Render an offer letter document, store it encrypted at rest, and return the Document record."""
    person = offer.person
    role = offer.role
    dept = offer.department
    team = offer.team
    manager = offer.manager
    comp = offer.compensation_enc or {}
    base_salary = comp.get("base_salary")
    currency = comp.get("currency", "USD")
    bonus_pct = comp.get("bonus_target_pct")
    equity = comp.get("equity_shares")

    comp_line = f"{currency} ${base_salary:,}/year" if isinstance(base_salary, (int, float)) else str(comp)
    if bonus_pct:
        comp_line += f" + {bonus_pct}% annual target bonus"
    if equity:
        comp_line += f" + {equity:,} equity options"

    text_body = (
        f"PEOPLEOS EMPLOYMENT OFFER LETTER\n"
        f"================================\n\n"
        f"Candidate: {person.full_name}\n"
        f"Position: {role.title} ({role.level})\n"
        f"Department: {dept.name}\n"
        f"Team: {team.name if team else 'To Be Assigned'}\n"
        f"Reporting Manager: {manager.full_name if manager else 'To Be Assigned'}\n"
        f"Start Date: {offer.start_date.isoformat()}\n"
        f"Compensation: {comp_line}\n\n"
        f"Terms & E-Signature Consent:\n"
        f"By signing this offer electronically in PeopleOS, you confirm acceptance of the role, start date,\n"
        f"and compensation terms above. Your electronic signature, timestamp, IP address, and this document's\n"
        f"SHA-256 cryptographic digest will be recorded in the immutable audit trail.\n"
    )
    raw = text_body.encode("utf-8")
    storage_key, checksum, size_bytes = save_blob(raw, encrypt=True)

    doc = Document(
        owner_person_id=offer.person_id,
        category="offer_letter",
        title=f"Offer_Letter_{person.first_name}_{person.last_name}.txt",
        storage_key=storage_key,
        mime_type="text/plain",
        size_bytes=size_bytes,
        sha256_checksum=checksum,
        is_encrypted=True,
        extracted_text=text_body,
        uploaded_by_user_id=actor.id if actor else None,
    )
    db.add(doc)
    db.flush()
    return doc


def select_onboarding_template(db: Session, *, role_id, department_id) -> ChecklistTemplate | None:
    """Resolve the most specific checklist template: role-specific -> department-specific -> default."""
    if role_id is not None:
        tpl = db.scalar(
            select(ChecklistTemplate)
            .options(selectinload(ChecklistTemplate.items))
            .where(ChecklistTemplate.role_id == role_id)
            .limit(1)
        )
        if tpl is not None:
            return tpl
    if department_id is not None:
        tpl = db.scalar(
            select(ChecklistTemplate)
            .options(selectinload(ChecklistTemplate.items))
            .where(ChecklistTemplate.department_id == department_id, ChecklistTemplate.role_id.is_(None))
            .limit(1)
        )
        if tpl is not None:
            return tpl
    return db.scalar(
        select(ChecklistTemplate)
        .options(selectinload(ChecklistTemplate.items))
        .where(ChecklistTemplate.is_default.is_(True))
        .limit(1)
    )


def spawn_onboarding_for_hire(
    db: Session,
    *,
    person: Person,
    offer: Offer,
    hr_actor: User | None = None,
) -> tuple[list[OnboardingTask], list[PersonComplianceRecord]]:
    """Instantiate role-templated onboarding tasks and mandatory compliance records for a confirmed hire."""
    template = select_onboarding_template(db, role_id=offer.role_id, department_id=offer.department_id)
    created_tasks: list[OnboardingTask] = []

    anchor_date = offer.start_date or date.today()
    if template is not None:
        for item in template.items:
            if item.assignee_role == "employee":
                assignee_id = person.id
            elif item.assignee_role == "manager":
                assignee_id = offer.manager_id
            elif item.assignee_role == "hr" and hr_actor is not None:
                assignee_id = hr_actor.person_id
            else:
                assignee_id = person.id

            task = OnboardingTask(
                person_id=person.id,
                offer_id=offer.id,
                template_item_id=item.id,
                title=item.title,
                description=item.description,
                assigned_to_person_id=assignee_id,
                assignee_role=item.assignee_role,
                required_document_category=item.required_document_category,
                due_date=anchor_date + timedelta(days=item.due_offset_days),
                status="pending",
            )
            db.add(task)
            created_tasks.append(task)

    # Assign mandatory compliance items not yet attached to this person
    mandatory_items = db.scalars(select(ComplianceItem).where(ComplianceItem.is_mandatory.is_(True))).all()
    existing_item_ids = set(
        db.scalars(
            select(PersonComplianceRecord.compliance_item_id).where(PersonComplianceRecord.person_id == person.id)
        ).all()
    )
    created_compliance: list[PersonComplianceRecord] = []
    for citem in mandatory_items:
        if citem.id in existing_item_ids:
            continue
        rec = PersonComplianceRecord(
            person_id=person.id,
            compliance_item_id=citem.id,
            status="pending",
        )
        db.add(rec)
        created_compliance.append(rec)

    db.flush()
    return created_tasks, created_compliance
