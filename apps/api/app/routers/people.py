"""People & lifecycle router with least-privilege scoping, audited PII reveal, and human-gated transitions."""

from __future__ import annotations

from datetime import date
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.audit import record_audit
from app.core.crypto import compute_blind_index
from app.core.database import get_db
from app.core.rbac import (
    allowed_sensitive_fields,
    can_view_person_profile,
    get_accessible_person_ids,
    get_current_user,
    get_manager_report_ids,
    require_roles,
)
from app.models.core import LifecycleStage, Person, PersonSkill, PersonStatus, Skill, SystemRole, User
from app.schemas.core import (
    PaginatedPeople,
    PersonCreate,
    PersonOut,
    PersonSkillIn,
    PersonSkillOut,
    PersonTransitionRequest,
    PersonUpdate,
    SensitivePIIPayload,
)

router = APIRouter(prefix="/people", tags=["People"])

VALID_TRANSITIONS: dict[str, set[str]] = {
    LifecycleStage.CANDIDATE.value: {LifecycleStage.EMPLOYEE.value, LifecycleStage.ARCHIVED.value},
    LifecycleStage.EMPLOYEE.value: {LifecycleStage.ALUMNI.value},
    LifecycleStage.ALUMNI.value: {LifecycleStage.CANDIDATE.value},
    LifecycleStage.ARCHIVED.value: {LifecycleStage.CANDIDATE.value},
}


def _apply_sensitive_payload(person: Person, sensitive: SensitivePIIPayload, allowed_keys: set[str]) -> list[str]:
    changed: list[str] = []
    data = sensitive.model_dump(exclude_unset=True)
    for key, val in data.items():
        if key not in allowed_keys:
            continue
        if key == "personal_email":
            person.personal_email_enc = val
            person.personal_email_hash = compute_blind_index(val)
        elif key == "phone":
            person.phone_enc = val
        elif key == "home_address":
            person.home_address_enc = val
        elif key == "date_of_birth":
            person.date_of_birth_enc = val
        elif key == "national_id":
            person.national_id_enc = val
            person.national_id_hash = compute_blind_index(val)
        elif key == "bank_details":
            person.bank_details_enc = val
        elif key == "emergency_contact":
            person.emergency_contact_enc = val
        elif key == "compensation":
            person.compensation_enc = val
        changed.append(key)
    return changed


def _serialize_person(
    db: Session,
    person: Person,
    caller: User,
    *,
    include_sensitive: bool = False,
) -> PersonOut:
    allowed_fields = allowed_sensitive_fields(db, caller, person.id)
    sensitive_dict: dict[str, Any] | None = None
    if include_sensitive and allowed_fields:
        all_sensitive = {
            "personal_email": person.personal_email_enc,
            "phone": person.phone_enc,
            "home_address": person.home_address_enc,
            "date_of_birth": person.date_of_birth_enc,
            "national_id": person.national_id_enc,
            "bank_details": person.bank_details_enc,
            "emergency_contact": person.emergency_contact_enc,
            "compensation": person.compensation_enc,
        }
        sensitive_dict = {k: v for k, v in all_sensitive.items() if k in allowed_fields}

    skills_out = [
        PersonSkillOut(
            id=ps.id,
            skill_id=ps.skill_id,
            skill_name=ps.skill.name if ps.skill else "",
            category=ps.skill.category if ps.skill else "technical",
            proficiency_level=ps.proficiency_level,
            source=ps.source,
        )
        for ps in (person.skills or [])
    ]

    return PersonOut(
        id=person.id,
        lifecycle_stage=person.lifecycle_stage,
        status=person.status,
        first_name=person.first_name,
        last_name=person.last_name,
        full_name=person.full_name,
        work_email=person.work_email,
        role_id=person.role_id,
        role_title=person.role.title if person.role else None,
        department_id=person.department_id,
        department_name=person.department.name if person.department else None,
        team_id=person.team_id,
        team_name=person.team.name if person.team else None,
        manager_id=person.manager_id,
        manager_name=person.manager.full_name if person.manager else None,
        hire_date=person.hire_date,
        termination_date=person.termination_date,
        anonymized_at=person.anonymized_at,
        can_view_sensitive=bool(allowed_fields),
        sensitive=sensitive_dict,
        skills=skills_out,
    )


@router.get("", response_model=PaginatedPeople)
def list_people(
    lifecycle_stage: str | None = Query(default=None),
    person_status: str | None = Query(default=None, alias="status"),
    department_id: uuid.UUID | None = Query(default=None),
    team_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedPeople:
    stmt = select(Person).options(
        selectinload(Person.role),
        selectinload(Person.department),
        selectinload(Person.team),
        selectinload(Person.manager),
        selectinload(Person.skills).selectinload(PersonSkill.skill),
    )

    # Strict least-privilege scoping
    if current_user.system_role == SystemRole.CANDIDATE.value:
        stmt = stmt.where(Person.id == current_user.person_id)
    elif current_user.system_role == SystemRole.MANAGER.value:
        accessible_ids = get_accessible_person_ids(db, current_user) or {current_user.person_id}
        stmt = stmt.where(Person.id.in_(accessible_ids))
    elif current_user.system_role == SystemRole.EMPLOYEE.value:
        # Employees see active employee public directory + themselves (never candidates/alumni PII)
        stmt = stmt.where(
            or_(
                Person.id == current_user.person_id,
                (Person.lifecycle_stage == LifecycleStage.EMPLOYEE.value)
                & (Person.status == PersonStatus.ACTIVE.value),
            )
        )

    if lifecycle_stage:
        stmt = stmt.where(Person.lifecycle_stage == lifecycle_stage)
    if person_status:
        stmt = stmt.where(Person.status == person_status)
    if department_id:
        stmt = stmt.where(Person.department_id == department_id)
    if team_id:
        stmt = stmt.where(Person.team_id == team_id)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Person.first_name.ilike(like),
                Person.last_name.ilike(like),
                Person.work_email.ilike(like),
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Person.last_name.asc(), Person.first_name.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return PaginatedPeople(
        items=[_serialize_person(db, p, current_user, include_sensitive=False) for p in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=PersonOut, status_code=status.HTTP_201_CREATED)
def create_person(
    payload: PersonCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> PersonOut:
    person = Person(
        first_name=payload.first_name,
        last_name=payload.last_name,
        work_email=payload.work_email.lower() if payload.work_email else None,
        lifecycle_stage=payload.lifecycle_stage,
        status=payload.status,
        role_id=payload.role_id,
        department_id=payload.department_id,
        team_id=payload.team_id,
        manager_id=payload.manager_id,
        hire_date=payload.hire_date,
    )
    if payload.sensitive:
        _apply_sensitive_payload(
            person,
            payload.sensitive,
            {
                "personal_email",
                "phone",
                "home_address",
                "date_of_birth",
                "national_id",
                "bank_details",
                "emergency_contact",
                "compensation",
            },
        )
    db.add(person)
    db.flush()

    record_audit(
        db,
        action="CREATE",
        resource_type="person",
        resource_id=person.id,
        actor=current_user,
        target_person_id=person.id,
        diff={
            "lifecycle_stage": person.lifecycle_stage,
            "first_name": person.first_name,
            "last_name": person.last_name,
            "has_sensitive": payload.sensitive is not None,
        },
        request=request,
    )
    db.commit()
    db.refresh(person)
    return _serialize_person(db, person, current_user, include_sensitive=False)


@router.get("/{person_id}", response_model=PersonOut)
def get_person(
    person_id: uuid.UUID,
    request: Request,
    include_sensitive: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PersonOut:
    person = db.scalar(
        select(Person)
        .options(
            selectinload(Person.role),
            selectinload(Person.department),
            selectinload(Person.team),
            selectinload(Person.manager),
            selectinload(Person.skills).selectinload(PersonSkill.skill),
        )
        .where(Person.id == person_id)
    )
    if person is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Person not found."})

    # Employee can view public employee directory profile (non-sensitive only); Manager strictly reports/self
    if not can_view_person_profile(db, current_user, person.id):
        if current_user.system_role == SystemRole.EMPLOYEE.value and person.lifecycle_stage == LifecycleStage.EMPLOYEE.value:
            if include_sensitive:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={"code": "FORBIDDEN_PII", "message": "You may not access sensitive PII for other employees."},
                )
            return _serialize_person(db, person, current_user, include_sensitive=False)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied under least-privilege scoping."},
        )

    if include_sensitive:
        fields = sorted(allowed_sensitive_fields(db, current_user, person.id))
        if not fields:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "FORBIDDEN_PII", "message": "You are not authorized to decrypt sensitive fields."},
            )
        record_audit(
            db,
            action="READ",
            resource_type="person_sensitive_pii",
            resource_id=person.id,
            actor=current_user,
            target_person_id=person.id,
            diff={"decrypted_fields": fields},
            request=request,
        )
        db.commit()

    return _serialize_person(db, person, current_user, include_sensitive=include_sensitive)


@router.patch("/{person_id}", response_model=PersonOut)
def update_person(
    person_id: uuid.UUID,
    payload: PersonUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PersonOut:
    person = db.get(Person, person_id)
    if person is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Person not found."})

    is_hr_admin = current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value)
    is_self = current_user.person_id == person.id
    if not is_hr_admin and not is_self:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN_EDIT", "message": "Only HR, Admin, or the person themselves may update this record."},
        )

    diff: dict[str, Any] = {}
    if is_hr_admin:
        for attr in ("first_name", "last_name", "status", "role_id", "department_id", "team_id", "manager_id", "hire_date"):
            val = getattr(payload, attr)
            if val is not None:
                setattr(person, attr, val)
                diff[attr] = str(val)
        if payload.work_email is not None:
            person.work_email = payload.work_email.lower()
            diff["work_email"] = person.work_email

    if payload.sensitive is not None:
        editable_sensitive = (
            {
                "personal_email",
                "phone",
                "home_address",
                "date_of_birth",
                "national_id",
                "bank_details",
                "emergency_contact",
                "compensation",
            }
            if is_hr_admin
            else {"personal_email", "phone", "home_address", "emergency_contact", "bank_details"}
        )
        changed_sensitive = _apply_sensitive_payload(person, payload.sensitive, editable_sensitive)
        for field_name in changed_sensitive:
            diff[field_name] = "[ENCRYPTED_CHANGED]"

    record_audit(
        db,
        action="UPDATE",
        resource_type="person",
        resource_id=person.id,
        actor=current_user,
        target_person_id=person.id,
        diff=diff,
        request=request,
    )
    db.commit()
    db.refresh(person)
    return _serialize_person(db, person, current_user, include_sensitive=False)


@router.post("/{person_id}/transition", response_model=PersonOut)
def transition_person_lifecycle(
    person_id: uuid.UUID,
    payload: PersonTransitionRequest,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> PersonOut:
    """Human-gated Person lifecycle transition (Candidate -> Employee -> Alumni)."""
    person = db.get(Person, person_id)
    if person is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Person not found."})

    allowed_targets = VALID_TRANSITIONS.get(person.lifecycle_stage, set())
    if payload.target_stage not in allowed_targets:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "INVALID_LIFECYCLE_TRANSITION",
                "message": f"Cannot transition from '{person.lifecycle_stage}' to '{payload.target_stage}'.",
            },
        )

    previous_stage = person.lifecycle_stage
    person.lifecycle_stage = payload.target_stage
    effective = payload.effective_date or date.today()

    if payload.target_stage == LifecycleStage.EMPLOYEE.value:
        person.status = PersonStatus.ACTIVE.value
        person.hire_date = person.hire_date or effective
        if payload.role_id:
            person.role_id = payload.role_id
        if payload.department_id:
            person.department_id = payload.department_id
        if payload.team_id:
            person.team_id = payload.team_id
        if payload.manager_id:
            person.manager_id = payload.manager_id
        if person.user and person.user.system_role == SystemRole.CANDIDATE.value:
            person.user.system_role = SystemRole.EMPLOYEE.value
    elif payload.target_stage == LifecycleStage.ALUMNI.value:
        person.status = PersonStatus.TERMINATED.value
        person.termination_date = effective
        if person.user:
            person.user.is_active = False

    record_audit(
        db,
        action="DECISION",
        resource_type="person_lifecycle",
        resource_id=person.id,
        actor=current_user,
        target_person_id=person.id,
        diff={
            "from_stage": previous_stage,
            "to_stage": payload.target_stage,
            "decision_reason": payload.decision_reason,
            "effective_date": effective.isoformat(),
            "human_decision": True,
        },
        request=request,
    )
    db.commit()
    db.refresh(person)
    return _serialize_person(db, person, current_user, include_sensitive=False)


@router.put("/{person_id}/skills", response_model=list[PersonSkillOut])
def replace_person_skills(
    person_id: uuid.UUID,
    items: list[PersonSkillIn],
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PersonSkillOut]:
    person = db.get(Person, person_id)
    if person is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Person not found."})

    allowed = (
        current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value)
        or current_user.person_id == person_id
        or (current_user.system_role == SystemRole.MANAGER.value and person_id in get_manager_report_ids(db, current_user.person_id))
    )
    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Cannot edit skills for this person."})

    db.query(PersonSkill).filter(PersonSkill.person_id == person_id).delete()
    db.flush()

    created: list[PersonSkill] = []
    for item in items:
        skill = db.get(Skill, item.skill_id)
        if skill is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"code": "INVALID_SKILL", "message": f"Skill {item.skill_id} not found."})
        ps = PersonSkill(
            person_id=person_id,
            skill_id=item.skill_id,
            proficiency_level=item.proficiency_level,
            source=item.source,
            verified_by_person_id=current_user.person_id if current_user.person_id != person_id else None,
        )
        db.add(ps)
        created.append(ps)

    record_audit(
        db,
        action="UPDATE",
        resource_type="person_skills",
        resource_id=person_id,
        actor=current_user,
        target_person_id=person_id,
        diff={"skills_count": len(created)},
        request=request,
    )
    db.commit()
    return [
        PersonSkillOut(
            id=ps.id,
            skill_id=ps.skill_id,
            skill_name=ps.skill.name,
            category=ps.skill.category,
            proficiency_level=ps.proficiency_level,
            source=ps.source,
        )
        for ps in db.scalars(
            select(PersonSkill).options(selectinload(PersonSkill.skill)).where(PersonSkill.person_id == person_id)
        ).all()
    ]
