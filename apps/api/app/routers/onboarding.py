"""Onboarding checklist templates and task completion router (with document collection enforcement)."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.audit import record_audit
from app.core.database import get_db
from app.core.rbac import get_accessible_person_ids, get_current_user, require_roles
from app.models.core import Document, SystemRole, User
from app.models.onboarding import ChecklistTemplate, ChecklistTemplateItem, OnboardingTask
from app.schemas.onboarding import (
    ChecklistTemplateCreate,
    ChecklistTemplateItemOut,
    ChecklistTemplateOut,
    OnboardingTaskCompleteRequest,
    OnboardingTaskOut,
    OnboardingTasksResponse,
)

router = APIRouter(prefix="/onboarding", tags=["Onboarding Checklists"])


def _serialize_template(tpl: ChecklistTemplate) -> ChecklistTemplateOut:
    return ChecklistTemplateOut(
        id=tpl.id,
        name=tpl.name,
        role_id=tpl.role_id,
        department_id=tpl.department_id,
        is_default=tpl.is_default,
        items=[
            ChecklistTemplateItemOut(
                id=it.id,
                title=it.title,
                description=it.description,
                assignee_role=it.assignee_role,
                due_offset_days=it.due_offset_days,
                required_document_category=it.required_document_category,
                sort_order=it.sort_order,
            )
            for it in tpl.items
        ],
        created_at=tpl.created_at,
    )


def _serialize_task(task: OnboardingTask) -> OnboardingTaskOut:
    return OnboardingTaskOut(
        id=task.id,
        person_id=task.person_id,
        person_name=task.person.full_name if task.person else "",
        offer_id=task.offer_id,
        title=task.title,
        description=task.description,
        assigned_to_person_id=task.assigned_to_person_id,
        assignee_role=task.assignee_role,
        required_document_category=task.required_document_category,
        due_date=task.due_date,
        status=task.status,
        linked_document_id=task.linked_document_id,
        linked_document_title=task.linked_document.title if task.linked_document else None,
        completed_at=task.completed_at,
    )


@router.get("/templates", response_model=list[ChecklistTemplateOut])
def list_templates(
    _current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> list[ChecklistTemplateOut]:
    templates = db.scalars(
        select(ChecklistTemplate).options(selectinload(ChecklistTemplate.items)).order_by(ChecklistTemplate.name.asc())
    ).all()
    return [_serialize_template(t) for t in templates]


@router.post("/templates", response_model=ChecklistTemplateOut, status_code=status.HTTP_201_CREATED)
def create_template(
    payload: ChecklistTemplateCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> ChecklistTemplateOut:
    tpl = ChecklistTemplate(
        name=payload.name.strip(),
        role_id=payload.role_id,
        department_id=payload.department_id,
        is_default=payload.is_default,
    )
    for idx, item in enumerate(payload.items):
        tpl.items.append(
            ChecklistTemplateItem(
                title=item.title,
                description=item.description,
                assignee_role=item.assignee_role,
                due_offset_days=item.due_offset_days,
                required_document_category=item.required_document_category,
                sort_order=item.sort_order or idx,
            )
        )
    db.add(tpl)
    db.flush()
    record_audit(
        db,
        action="CREATE",
        resource_type="checklist_template",
        resource_id=tpl.id,
        actor=current_user,
        diff={"name": tpl.name, "items_count": len(tpl.items)},
        request=request,
    )
    db.commit()
    db.refresh(tpl)
    return _serialize_template(tpl)


@router.put("/templates/{template_id}", response_model=ChecklistTemplateOut)
def update_template(
    template_id: uuid.UUID,
    payload: ChecklistTemplateCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> ChecklistTemplateOut:
    tpl = db.scalar(
        select(ChecklistTemplate).options(selectinload(ChecklistTemplate.items)).where(ChecklistTemplate.id == template_id)
    )
    if tpl is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Template not found."})

    tpl.name = payload.name.strip()
    tpl.role_id = payload.role_id
    tpl.department_id = payload.department_id
    tpl.is_default = payload.is_default
    tpl.items.clear()
    db.flush()

    for idx, item in enumerate(payload.items):
        tpl.items.append(
            ChecklistTemplateItem(
                title=item.title,
                description=item.description,
                assignee_role=item.assignee_role,
                due_offset_days=item.due_offset_days,
                required_document_category=item.required_document_category,
                sort_order=item.sort_order or idx,
            )
        )

    record_audit(
        db,
        action="UPDATE",
        resource_type="checklist_template",
        resource_id=tpl.id,
        actor=current_user,
        diff={"name": tpl.name, "items_count": len(tpl.items)},
        request=request,
    )
    db.commit()
    db.refresh(tpl)
    return _serialize_template(tpl)


@router.get("/tasks", response_model=OnboardingTasksResponse)
def list_onboarding_tasks(
    person_id: uuid.UUID | None = Query(default=None),
    task_status: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OnboardingTasksResponse:
    stmt = select(OnboardingTask).options(
        selectinload(OnboardingTask.person),
        selectinload(OnboardingTask.linked_document),
    )

    accessible = get_accessible_person_ids(db, current_user)
    if accessible is not None:
        stmt = stmt.where(OnboardingTask.person_id.in_(accessible))

    if person_id:
        if accessible is not None and person_id not in accessible:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})
        stmt = stmt.where(OnboardingTask.person_id == person_id)
    if task_status:
        stmt = stmt.where(OnboardingTask.status == task_status)

    tasks = db.scalars(stmt.order_by(OnboardingTask.due_date.asc().nulls_last(), OnboardingTask.created_at.asc())).all()
    total = len(tasks)
    completed = sum(1 for t in tasks if t.status == "completed")
    pct = round((completed / total) * 100, 1) if total else 0.0

    return OnboardingTasksResponse(
        items=[_serialize_task(t) for t in tasks],
        total=total,
        completed=completed,
        progress_pct=pct,
    )


@router.post("/tasks/{task_id}/complete", response_model=OnboardingTaskOut)
def complete_onboarding_task(
    task_id: uuid.UUID,
    payload: OnboardingTaskCompleteRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OnboardingTaskOut:
    task = db.scalar(
        select(OnboardingTask)
        .options(selectinload(OnboardingTask.person), selectinload(OnboardingTask.linked_document))
        .where(OnboardingTask.id == task_id)
    )
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Onboarding task not found."})

    accessible = get_accessible_person_ids(db, current_user)
    if accessible is not None and task.person_id not in accessible and task.assigned_to_person_id != current_user.person_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Not permitted to complete this task."})

    if task.required_document_category and not payload.linked_document_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "DOCUMENT_REQUIRED",
                "message": f"This task requires attaching a '{task.required_document_category}' document.",
            },
        )

    if payload.linked_document_id:
        doc = db.get(Document, payload.linked_document_id)
        if doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "DOCUMENT_NOT_FOUND", "message": "Linked document not found."})
        task.linked_document_id = doc.id
        task.linked_document = doc

    task.status = "completed"
    task.completed_by_user_id = current_user.id
    task.completed_at = datetime.now(timezone.utc)

    record_audit(
        db,
        action="UPDATE",
        resource_type="onboarding_task",
        resource_id=task.id,
        actor=current_user,
        target_person_id=task.person_id,
        diff={"status": "completed", "title": task.title, "linked_document_id": str(task.linked_document_id) if task.linked_document_id else None},
        request=request,
    )
    db.commit()
    return _serialize_task(task)
