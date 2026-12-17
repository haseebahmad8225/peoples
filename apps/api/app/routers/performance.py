"""Phase 4 Performance router: Goals/OKRs, Continuous Feedback, Encrypted 1:1 Notes, Review Cycles & Human-Approved AI Review Summaries."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.audit import record_audit
from app.core.database import get_db
from app.core.rbac import get_accessible_person_ids, get_manager_report_ids, require_roles
from app.models.core import LifecycleStage, Person, PersonStatus, SystemRole, User
from app.models.performance import FeedbackEntry, Goal, OneOnOneNote, PerformanceReview, ReviewCycle
from app.schemas.performance import (
    FeedbackCreate,
    FeedbackOut,
    GoalCreate,
    GoalOut,
    GoalUpdate,
    ManagerReviewEditRequest,
    OneOnOneCreate,
    OneOnOneOut,
    OneOnOneUpdate,
    PerformanceReviewOut,
    ReviewCycleCreate,
    ReviewCycleOut,
    SelfAssessmentRequest,
)
from app.services.performance.review_service import (
    compute_goal_progress,
    generate_ai_review_draft,
    has_meaningful_manager_edit,
)

router = APIRouter(prefix="/performance", tags=["Performance"])

INTERNAL_ROLES = (SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER, SystemRole.EMPLOYEE)


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------

def _serialize_goal(goal: Goal) -> GoalOut:
    return GoalOut(
        id=goal.id,
        owner_person_id=goal.owner_person_id,
        owner_name=goal.owner.full_name if goal.owner else "",
        team_id=goal.team_id,
        team_name=goal.team.name if goal.team else None,
        parent_goal_id=goal.parent_goal_id,
        cycle_id=goal.cycle_id,
        title=goal.title,
        description=goal.description,
        key_results=goal.key_results or [],
        progress_pct=goal.progress_pct,
        status=goal.status,
        due_date=goal.due_date,
        updated_at=goal.updated_at,
    )


def _serialize_feedback(fb: FeedbackEntry) -> FeedbackOut:
    return FeedbackOut(
        id=fb.id,
        from_person_id=fb.from_person_id,
        from_person_name=fb.from_person.full_name if fb.from_person else "",
        to_person_id=fb.to_person_id,
        to_person_name=fb.to_person.full_name if fb.to_person else "",
        visibility=fb.visibility,
        category=fb.category,
        content=fb.content,
        linked_goal_id=fb.linked_goal_id,
        linked_goal_title=fb.linked_goal.title if fb.linked_goal else None,
        created_at=fb.created_at,
    )


def _serialize_one_on_one(note: OneOnOneNote, caller: User) -> OneOnOneOut:
    can_see_private = caller.person_id == note.manager_person_id or caller.system_role == SystemRole.ADMIN.value
    return OneOnOneOut(
        id=note.id,
        manager_person_id=note.manager_person_id,
        manager_name=note.manager.full_name if note.manager else "",
        report_person_id=note.report_person_id,
        report_name=note.report.full_name if note.report else "",
        meeting_date=note.meeting_date,
        agenda_items=note.agenda_items or [],
        shared_notes=note.shared_notes,
        can_view_private_notes=can_see_private,
        manager_private_notes=note.manager_private_notes_enc if can_see_private else None,
        action_items=note.action_items or [],
        updated_at=note.updated_at,
    )


def _serialize_review(rev: PerformanceReview, caller: User) -> PerformanceReviewOut:
    is_subject_only = (
        caller.person_id == rev.subject_person_id
        and caller.system_role not in (SystemRole.ADMIN.value, SystemRole.HR.value)
    )
    is_shared = rev.status in ("shared_with_employee", "acknowledged")
    return PerformanceReviewOut(
        id=rev.id,
        cycle_id=rev.cycle_id,
        cycle_name=rev.cycle.name if rev.cycle else "",
        subject_person_id=rev.subject_person_id,
        subject_name=rev.subject.full_name if rev.subject else "",
        manager_person_id=rev.manager_person_id,
        manager_name=rev.manager.full_name if rev.manager else "",
        status=rev.status,
        self_assessment=rev.self_assessment,
        # Never expose internal AI draft to the subject employee; managers/HR/Admin see AI draft + reasoning
        ai_draft_summary=None if is_subject_only else rev.ai_draft_summary,
        ai_draft_reasoning=None if is_subject_only else rev.ai_draft_reasoning,
        ai_draft_generated_at=None if is_subject_only else rev.ai_draft_generated_at,
        # Subject employee sees manager's approved summary & rating only once shared
        manager_final_summary=rev.manager_final_summary if (not is_subject_only or is_shared) else None,
        manager_edited_from_draft=rev.manager_edited_from_draft,
        rating=rev.rating if (not is_subject_only or is_shared) else None,
        promotion_recommended=rev.promotion_recommended if not is_subject_only else False,
        approved_at=rev.approved_at if (not is_subject_only or is_shared) else None,
        shared_at=rev.shared_at,
        employee_acknowledged_at=rev.employee_acknowledged_at,
        updated_at=rev.updated_at,
    )


def _can_manage_review(db: Session, caller: User, rev: PerformanceReview) -> bool:
    if caller.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value):
        return True
    if caller.person_id == rev.manager_person_id:
        return True
    if caller.system_role == SystemRole.MANAGER.value:
        return rev.subject_person_id in get_manager_report_ids(db, caller.person_id)
    return False


# ---------------------------------------------------------------------------
# Goals & OKRs
# ---------------------------------------------------------------------------

@router.get("/goals", response_model=list[GoalOut])
def list_goals(
    owner_person_id: uuid.UUID | None = Query(default=None),
    goal_status: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> list[GoalOut]:
    stmt = select(Goal).options(selectinload(Goal.owner), selectinload(Goal.team))
    accessible = get_accessible_person_ids(db, current_user)
    if accessible is not None:
        caller_person = db.get(Person, current_user.person_id)
        if caller_person and caller_person.team_id:
            stmt = stmt.where(or_(Goal.owner_person_id.in_(accessible), Goal.team_id == caller_person.team_id))
        else:
            stmt = stmt.where(Goal.owner_person_id.in_(accessible))

    if owner_person_id:
        if accessible is not None and owner_person_id not in accessible:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})
        stmt = stmt.where(Goal.owner_person_id == owner_person_id)
    if goal_status:
        stmt = stmt.where(Goal.status == goal_status)

    goals = db.scalars(stmt.order_by(Goal.updated_at.desc())).all()
    return [_serialize_goal(g) for g in goals]


@router.post("/goals", response_model=GoalOut, status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreate,
    request: Request,
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> GoalOut:
    target_owner_id = payload.owner_person_id or current_user.person_id
    accessible = get_accessible_person_ids(db, current_user)
    if accessible is not None and target_owner_id not in accessible:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Cannot create goals outside your reporting scope."})

    krs = [kr.model_dump() for kr in payload.key_results]
    progress = compute_goal_progress(krs)
    goal = Goal(
        owner_person_id=target_owner_id,
        team_id=payload.team_id,
        parent_goal_id=payload.parent_goal_id,
        cycle_id=payload.cycle_id,
        title=payload.title.strip(),
        description=payload.description,
        key_results=krs,
        progress_pct=progress,
        status=payload.status,
        due_date=payload.due_date,
    )
    db.add(goal)
    db.flush()

    record_audit(
        db,
        action="CREATE",
        resource_type="goal",
        resource_id=goal.id,
        actor=current_user,
        target_person_id=target_owner_id,
        diff={"title": goal.title, "progress_pct": goal.progress_pct},
        request=request,
    )
    db.commit()
    loaded = db.scalar(select(Goal).options(selectinload(Goal.owner), selectinload(Goal.team)).where(Goal.id == goal.id))
    assert loaded is not None
    return _serialize_goal(loaded)


@router.patch("/goals/{goal_id}", response_model=GoalOut)
def update_goal(
    goal_id: uuid.UUID,
    payload: GoalUpdate,
    request: Request,
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> GoalOut:
    goal = db.scalar(select(Goal).options(selectinload(Goal.owner), selectinload(Goal.team)).where(Goal.id == goal_id))
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Goal not found."})

    accessible = get_accessible_person_ids(db, current_user)
    if accessible is not None and goal.owner_person_id not in accessible:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Cannot update goals outside your scope."})

    if payload.title is not None:
        goal.title = payload.title.strip()
    if payload.description is not None:
        goal.description = payload.description
    if payload.due_date is not None:
        goal.due_date = payload.due_date
    if payload.key_results is not None:
        krs = [kr.model_dump() for kr in payload.key_results]
        goal.key_results = krs
        goal.progress_pct = compute_goal_progress(krs)
        if goal.progress_pct >= 100.0 and payload.status is None:
            goal.status = "completed"
    if payload.status is not None:
        goal.status = payload.status

    record_audit(
        db,
        action="UPDATE",
        resource_type="goal",
        resource_id=goal.id,
        actor=current_user,
        target_person_id=goal.owner_person_id,
        diff={"progress_pct": goal.progress_pct, "status": goal.status},
        request=request,
    )
    db.commit()
    db.refresh(goal)
    return _serialize_goal(goal)


@router.delete("/goals/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_goal(
    goal_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> None:
    goal = db.get(Goal, goal_id)
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Goal not found."})

    accessible = get_accessible_person_ids(db, current_user)
    if accessible is not None and goal.owner_person_id not in accessible:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})

    record_audit(
        db,
        action="DELETE",
        resource_type="goal",
        resource_id=goal.id,
        actor=current_user,
        target_person_id=goal.owner_person_id,
        diff={"title": goal.title},
        request=request,
    )
    db.delete(goal)
    db.commit()


# ---------------------------------------------------------------------------
# Continuous Feedback
# ---------------------------------------------------------------------------

@router.get("/feedback", response_model=list[FeedbackOut])
def list_feedback(
    to_person_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> list[FeedbackOut]:
    stmt = select(FeedbackEntry).options(
        selectinload(FeedbackEntry.from_person),
        selectinload(FeedbackEntry.to_person),
        selectinload(FeedbackEntry.linked_goal),
    )

    if current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value):
        pass
    elif current_user.system_role == SystemRole.MANAGER.value:
        report_ids = get_manager_report_ids(db, current_user.person_id)
        stmt = stmt.where(
            or_(
                FeedbackEntry.from_person_id == current_user.person_id,
                (FeedbackEntry.to_person_id == current_user.person_id) & (FeedbackEntry.visibility != "private_to_manager"),
                FeedbackEntry.to_person_id.in_(report_ids),
                FeedbackEntry.visibility == "public_team",
            )
        )
    else:
        # Employee sees authored feedback, shared/public feedback received, and public_team praise — NEVER private_to_manager
        stmt = stmt.where(
            or_(
                FeedbackEntry.from_person_id == current_user.person_id,
                (FeedbackEntry.to_person_id == current_user.person_id) & (FeedbackEntry.visibility != "private_to_manager"),
                FeedbackEntry.visibility == "public_team",
            )
        )

    if to_person_id:
        stmt = stmt.where(FeedbackEntry.to_person_id == to_person_id)

    rows = db.scalars(stmt.order_by(FeedbackEntry.created_at.desc()).limit(100)).all()
    return [_serialize_feedback(fb) for fb in rows]


@router.post("/feedback", response_model=FeedbackOut, status_code=status.HTTP_201_CREATED)
def create_feedback(
    payload: FeedbackCreate,
    request: Request,
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> FeedbackOut:
    recipient = db.get(Person, payload.to_person_id)
    if recipient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Recipient not found."})

    fb = FeedbackEntry(
        from_person_id=current_user.person_id,
        to_person_id=payload.to_person_id,
        visibility=payload.visibility,
        category=payload.category,
        content=payload.content.strip(),
        linked_goal_id=payload.linked_goal_id,
    )
    db.add(fb)
    db.flush()
    record_audit(
        db,
        action="CREATE",
        resource_type="feedback_entry",
        resource_id=fb.id,
        actor=current_user,
        target_person_id=fb.to_person_id,
        diff={"visibility": fb.visibility, "category": fb.category},
        request=request,
    )
    db.commit()
    loaded = db.scalar(
        select(FeedbackEntry)
        .options(selectinload(FeedbackEntry.from_person), selectinload(FeedbackEntry.to_person), selectinload(FeedbackEntry.linked_goal))
        .where(FeedbackEntry.id == fb.id)
    )
    assert loaded is not None
    return _serialize_feedback(loaded)


# ---------------------------------------------------------------------------
# 1:1 Notes (with AES-256-GCM Encrypted Manager Private Notes)
# ---------------------------------------------------------------------------

@router.get("/one-on-ones", response_model=list[OneOnOneOut])
def list_one_on_ones(
    report_person_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> list[OneOnOneOut]:
    stmt = select(OneOnOneNote).options(selectinload(OneOnOneNote.manager), selectinload(OneOnOneNote.report))

    if current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value):
        pass
    elif current_user.system_role == SystemRole.MANAGER.value:
        report_ids = get_manager_report_ids(db, current_user.person_id)
        stmt = stmt.where(
            or_(
                OneOnOneNote.manager_person_id == current_user.person_id,
                OneOnOneNote.report_person_id == current_user.person_id,
                OneOnOneNote.report_person_id.in_(report_ids),
            )
        )
    else:
        stmt = stmt.where(OneOnOneNote.report_person_id == current_user.person_id)

    if report_person_id:
        accessible = get_accessible_person_ids(db, current_user)
        if accessible is not None and report_person_id not in accessible:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})
        stmt = stmt.where(OneOnOneNote.report_person_id == report_person_id)

    rows = db.scalars(stmt.order_by(OneOnOneNote.meeting_date.desc(), OneOnOneNote.updated_at.desc())).all()
    return [_serialize_one_on_one(n, current_user) for n in rows]


@router.post("/one-on-ones", response_model=OneOnOneOut, status_code=status.HTTP_201_CREATED)
def create_one_on_one(
    payload: OneOnOneCreate,
    request: Request,
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> OneOnOneOut:
    caller_person = db.get(Person, current_user.person_id)
    if payload.report_person_id and payload.report_person_id != current_user.person_id:
        # Manager / HR / Admin creating a 1:1 with a report
        accessible = get_accessible_person_ids(db, current_user)
        if accessible is not None and payload.report_person_id not in accessible:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Cannot create 1:1 outside your reporting tree."})
        report = db.get(Person, payload.report_person_id)
        if report is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Report not found."})
        manager_id = current_user.person_id
        report_id = report.id
        private_notes = payload.manager_private_notes
    else:
        # Employee creating a shared 1:1 agenda with their manager (cannot write manager_private_notes)
        if caller_person is None or caller_person.manager_id is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": "NO_MANAGER", "message": "No assigned manager for 1:1."})
        manager_id = caller_person.manager_id
        report_id = caller_person.id
        private_notes = None

    note = OneOnOneNote(
        manager_person_id=manager_id,
        report_person_id=report_id,
        meeting_date=payload.meeting_date,
        agenda_items=payload.agenda_items,
        shared_notes=payload.shared_notes,
        manager_private_notes_enc=private_notes,
        action_items=[a.model_dump() for a in payload.action_items],
    )
    db.add(note)
    db.flush()
    record_audit(
        db,
        action="CREATE",
        resource_type="one_on_one_note",
        resource_id=note.id,
        actor=current_user,
        target_person_id=report_id,
        diff={"meeting_date": note.meeting_date.isoformat(), "has_private_notes": bool(private_notes)},
        request=request,
    )
    db.commit()
    loaded = db.scalar(
        select(OneOnOneNote).options(selectinload(OneOnOneNote.manager), selectinload(OneOnOneNote.report)).where(OneOnOneNote.id == note.id)
    )
    assert loaded is not None
    return _serialize_one_on_one(loaded, current_user)


@router.patch("/one-on-ones/{note_id}", response_model=OneOnOneOut)
def update_one_on_one(
    note_id: uuid.UUID,
    payload: OneOnOneUpdate,
    request: Request,
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> OneOnOneOut:
    note = db.scalar(
        select(OneOnOneNote).options(selectinload(OneOnOneNote.manager), selectinload(OneOnOneNote.report)).where(OneOnOneNote.id == note_id)
    )
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "1:1 note not found."})

    is_manager_author = current_user.person_id == note.manager_person_id
    is_report = current_user.person_id == note.report_person_id
    is_admin = current_user.system_role == SystemRole.ADMIN.value
    if not (is_manager_author or is_report or is_admin):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})

    if payload.agenda_items is not None:
        note.agenda_items = payload.agenda_items
    if payload.shared_notes is not None:
        note.shared_notes = payload.shared_notes
    if payload.action_items is not None:
        note.action_items = [a.model_dump() for a in payload.action_items]
    if payload.manager_private_notes is not None:
        if not (is_manager_author or is_admin):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_PRIVATE_NOTE", "message": "Only the authoring manager may edit private 1:1 notes."})
        note.manager_private_notes_enc = payload.manager_private_notes

    record_audit(
        db,
        action="UPDATE",
        resource_type="one_on_one_note",
        resource_id=note.id,
        actor=current_user,
        target_person_id=note.report_person_id,
        diff={"updated_private_notes": payload.manager_private_notes is not None},
        request=request,
    )
    db.commit()
    db.refresh(note)
    return _serialize_one_on_one(note, current_user)


# ---------------------------------------------------------------------------
# Review Cycles & Human-Approved AI Review Summaries
# ---------------------------------------------------------------------------

@router.get("/cycles", response_model=list[ReviewCycleOut])
def list_review_cycles(
    _current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> list[ReviewCycleOut]:
    cycles = db.scalars(select(ReviewCycle).order_by(ReviewCycle.period_start.desc())).all()
    counts = dict(
        db.execute(select(PerformanceReview.cycle_id, func.count(PerformanceReview.id)).group_by(PerformanceReview.cycle_id)).all()
    )
    return [
        ReviewCycleOut(
            id=c.id,
            name=c.name,
            period_start=c.period_start,
            period_end=c.period_end,
            self_review_due=c.self_review_due,
            manager_review_due=c.manager_review_due,
            status=c.status,
            reviews_count=counts.get(c.id, 0),
            created_at=c.created_at,
        )
        for c in cycles
    ]


@router.post("/cycles", response_model=ReviewCycleOut, status_code=status.HTTP_201_CREATED)
def create_review_cycle(
    payload: ReviewCycleCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> ReviewCycleOut:
    cycle = ReviewCycle(
        name=payload.name.strip(),
        period_start=payload.period_start,
        period_end=payload.period_end,
        self_review_due=payload.self_review_due,
        manager_review_due=payload.manager_review_due,
        status="open" if payload.open_immediately else "draft",
    )
    db.add(cycle)
    db.flush()

    created_reviews = 0
    if payload.open_immediately:
        employees = db.scalars(
            select(Person).where(
                Person.lifecycle_stage == LifecycleStage.EMPLOYEE.value,
                Person.status == PersonStatus.ACTIVE.value,
                Person.manager_id.is_not(None),
            )
        ).all()
        for emp in employees:
            db.add(
                PerformanceReview(
                    cycle_id=cycle.id,
                    subject_person_id=emp.id,
                    manager_person_id=emp.manager_id,
                    status="not_started",
                )
            )
            created_reviews += 1

    record_audit(
        db,
        action="CREATE",
        resource_type="review_cycle",
        resource_id=cycle.id,
        actor=current_user,
        diff={"name": cycle.name, "status": cycle.status, "reviews_created": created_reviews},
        request=request,
    )
    db.commit()
    return ReviewCycleOut(
        id=cycle.id,
        name=cycle.name,
        period_start=cycle.period_start,
        period_end=cycle.period_end,
        self_review_due=cycle.self_review_due,
        manager_review_due=cycle.manager_review_due,
        status=cycle.status,
        reviews_count=created_reviews,
        created_at=cycle.created_at,
    )


@router.get("/reviews", response_model=list[PerformanceReviewOut])
def list_reviews(
    cycle_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> list[PerformanceReviewOut]:
    stmt = select(PerformanceReview).options(
        selectinload(PerformanceReview.cycle),
        selectinload(PerformanceReview.subject),
        selectinload(PerformanceReview.manager),
    )

    accessible = get_accessible_person_ids(db, current_user)
    if accessible is not None:
        stmt = stmt.where(PerformanceReview.subject_person_id.in_(accessible))
    if cycle_id:
        stmt = stmt.where(PerformanceReview.cycle_id == cycle_id)

    rows = db.scalars(stmt.order_by(PerformanceReview.updated_at.desc())).all()
    return [_serialize_review(r, current_user) for r in rows]


def _load_review(db: Session, review_id: uuid.UUID) -> PerformanceReview:
    rev = db.scalar(
        select(PerformanceReview)
        .options(
            selectinload(PerformanceReview.cycle),
            selectinload(PerformanceReview.subject),
            selectinload(PerformanceReview.manager),
        )
        .where(PerformanceReview.id == review_id)
    )
    if rev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Performance review not found."})
    return rev


@router.post("/reviews/{review_id}/self-assessment", response_model=PerformanceReviewOut)
def submit_self_assessment(
    review_id: uuid.UUID,
    payload: SelfAssessmentRequest,
    request: Request,
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> PerformanceReviewOut:
    rev = _load_review(db, review_id)
    if rev.subject_person_id != current_user.person_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN", "message": "Only the review subject may submit their self-assessment."})

    rev.self_assessment = payload.self_assessment.strip()
    if rev.status == "not_started":
        rev.status = "self_submitted"

    record_audit(
        db,
        action="UPDATE",
        resource_type="performance_review",
        resource_id=rev.id,
        actor=current_user,
        target_person_id=rev.subject_person_id,
        diff={"event": "self_assessment_submitted"},
        request=request,
    )
    db.commit()
    return _serialize_review(rev, current_user)


@router.post("/reviews/{review_id}/ai-draft", response_model=PerformanceReviewOut)
def draft_review_with_ai(
    review_id: uuid.UUID,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> PerformanceReviewOut:
    """Invoke provider-agnostic LLMService to draft a review summary (human manager must still edit & approve)."""
    rev = _load_review(db, review_id)
    if not _can_manage_review(db, current_user, rev):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Managers may only draft reviews for their own reports."})

    generate_ai_review_draft(db, review=rev, actor=current_user)
    db.commit()
    return _serialize_review(rev, current_user)


@router.patch("/reviews/{review_id}/manager-edit", response_model=PerformanceReviewOut)
def manager_edit_review(
    review_id: uuid.UUID,
    payload: ManagerReviewEditRequest,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> PerformanceReviewOut:
    rev = _load_review(db, review_id)
    if not _can_manage_review(db, current_user, rev):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Managers may only edit reviews for their own reports."})
    if rev.status in ("shared_with_employee", "acknowledged"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": "REVIEW_LOCKED", "message": "Shared reviews cannot be edited."})

    rev.manager_final_summary = payload.manager_final_summary.strip()
    rev.rating = payload.rating
    rev.promotion_recommended = payload.promotion_recommended
    rev.manager_edited_from_draft = has_meaningful_manager_edit(rev.ai_draft_summary, rev.manager_final_summary)
    rev.status = "manager_editing"

    record_audit(
        db,
        action="UPDATE",
        resource_type="performance_review",
        resource_id=rev.id,
        actor=current_user,
        target_person_id=rev.subject_person_id,
        diff={
            "event": "manager_edit",
            "rating": rev.rating,
            "promotion_recommended": rev.promotion_recommended,
            "manager_edited_from_draft": rev.manager_edited_from_draft,
        },
        request=request,
    )
    db.commit()
    return _serialize_review(rev, current_user)


@router.post("/reviews/{review_id}/approve", response_model=PerformanceReviewOut)
def approve_review(
    review_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> PerformanceReviewOut:
    """Hard human-in-the-loop gate: blocks approval unless the manager explicitly edited and rated the review."""
    rev = _load_review(db, review_id)
    if not _can_manage_review(db, current_user, rev):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})

    if not rev.manager_final_summary or rev.rating is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "REVIEW_REQUIRES_MANAGER_EDIT",
                "message": "Manager must write/edit the final summary and assign a rating before approving.",
            },
        )
    if not has_meaningful_manager_edit(rev.ai_draft_summary, rev.manager_final_summary):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "REVIEW_REQUIRES_MANAGER_EDIT",
                "message": "AI-drafted review summaries cannot be approved verbatim; the manager must meaningfully edit the final summary.",
            },
        )

    rev.manager_edited_from_draft = True
    rev.status = "approved"
    rev.approved_by_user_id = current_user.id
    rev.approved_at = datetime.now(timezone.utc)

    record_audit(
        db,
        action="DECISION",
        resource_type="performance_review_approval",
        resource_id=rev.id,
        actor=current_user,
        target_person_id=rev.subject_person_id,
        diff={
            "rating": rev.rating,
            "promotion_recommended": rev.promotion_recommended,
            "manager_edited_from_draft": True,
            "human_decision": True,
        },
        request=request,
    )
    db.commit()
    return _serialize_review(rev, current_user)


@router.post("/reviews/{review_id}/share", response_model=PerformanceReviewOut)
def share_review(
    review_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> PerformanceReviewOut:
    rev = _load_review(db, review_id)
    if not _can_manage_review(db, current_user, rev):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})
    if rev.status != "approved":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "REVIEW_NOT_APPROVED", "message": "Review must be edited and approved by a human manager before sharing."},
        )

    rev.status = "shared_with_employee"
    rev.shared_at = datetime.now(timezone.utc)
    record_audit(
        db,
        action="UPDATE",
        resource_type="performance_review",
        resource_id=rev.id,
        actor=current_user,
        target_person_id=rev.subject_person_id,
        diff={"status": "shared_with_employee"},
        request=request,
    )
    db.commit()
    return _serialize_review(rev, current_user)


@router.post("/reviews/{review_id}/acknowledge", response_model=PerformanceReviewOut)
def acknowledge_review(
    review_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> PerformanceReviewOut:
    rev = _load_review(db, review_id)
    if rev.subject_person_id != current_user.person_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN", "message": "Only the reviewed employee may acknowledge."})
    if rev.status != "shared_with_employee":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": "REVIEW_NOT_SHARED", "message": "Review has not been shared yet."})

    rev.status = "acknowledged"
    rev.employee_acknowledged_at = datetime.now(timezone.utc)
    record_audit(
        db,
        action="UPDATE",
        resource_type="performance_review",
        resource_id=rev.id,
        actor=current_user,
        target_person_id=rev.subject_person_id,
        diff={"status": "acknowledged"},
        request=request,
    )
    db.commit()
    return _serialize_review(rev, current_user)
