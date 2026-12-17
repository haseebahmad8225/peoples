"""Organization hierarchy (departments, teams, roles, org tree) and skills catalog endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.audit import record_audit
from app.core.database import get_db
from app.core.privacy import is_group_privacy_eligible
from app.core.rbac import get_current_user, require_roles
from app.models.core import Department, LifecycleStage, Person, PersonStatus, Role, Skill, SystemRole, Team, User
from app.schemas.core import DepartmentCreate, DepartmentOut, RoleCreate, RoleOut, SkillCreate, SkillOut, TeamCreate, TeamOut

router = APIRouter(tags=["Organization"])


@router.get("/org/departments", response_model=list[DepartmentOut])
def list_departments(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DepartmentOut]:
    depts = db.scalars(select(Department).order_by(Department.name.asc())).all()
    return [
        DepartmentOut(
            id=d.id,
            name=d.name,
            code=d.code,
            parent_department_id=d.parent_department_id,
            head_person_id=d.head_person_id,
            created_at=d.created_at,
        )
        for d in depts
    ]


@router.post("/org/departments", response_model=DepartmentOut, status_code=status.HTTP_201_CREATED)
def create_department(
    payload: DepartmentCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> DepartmentOut:
    dept = Department(**payload.model_dump())
    db.add(dept)
    db.flush()
    record_audit(db, action="CREATE", resource_type="department", resource_id=dept.id, actor=current_user, diff={"name": dept.name, "code": dept.code}, request=request)
    db.commit()
    return DepartmentOut(
        id=dept.id,
        name=dept.name,
        code=dept.code,
        parent_department_id=dept.parent_department_id,
        head_person_id=dept.head_person_id,
        created_at=dept.created_at,
    )


@router.get("/org/teams", response_model=list[TeamOut])
def list_teams(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TeamOut]:
    teams = db.scalars(select(Team).options(selectinload(Team.department)).order_by(Team.name.asc())).all()
    counts_rows = db.execute(
        select(Person.team_id, func.count(Person.id))
        .where(Person.lifecycle_stage == LifecycleStage.EMPLOYEE.value, Person.status == PersonStatus.ACTIVE.value)
        .group_by(Person.team_id)
    ).all()
    counts = {team_id: cnt for team_id, cnt in counts_rows if team_id is not None}

    managers = {
        p.id: p.full_name
        for p in db.scalars(
            select(Person).where(Person.id.in_([t.manager_person_id for t in teams if t.manager_person_id]))
        ).all()
    }

    return [
        TeamOut(
            id=t.id,
            department_id=t.department_id,
            department_name=t.department.name if t.department else None,
            name=t.name,
            manager_person_id=t.manager_person_id,
            manager_name=managers.get(t.manager_person_id) if t.manager_person_id else None,
            headcount=counts.get(t.id, 0),
            privacy_eligible=is_group_privacy_eligible(counts.get(t.id, 0)),
        )
        for t in teams
    ]


@router.post("/org/teams", response_model=TeamOut, status_code=status.HTTP_201_CREATED)
def create_team(
    payload: TeamCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> TeamOut:
    team = Team(**payload.model_dump())
    db.add(team)
    db.flush()
    record_audit(db, action="CREATE", resource_type="team", resource_id=team.id, actor=current_user, diff={"name": team.name}, request=request)
    db.commit()
    dept = db.get(Department, team.department_id)
    return TeamOut(
        id=team.id,
        department_id=team.department_id,
        department_name=dept.name if dept else None,
        name=team.name,
        manager_person_id=team.manager_person_id,
        manager_name=None,
        headcount=0,
        privacy_eligible=False,
    )


@router.get("/org/roles", response_model=list[RoleOut])
def list_roles(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RoleOut]:
    can_see_bands = current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value, SystemRole.MANAGER.value)
    roles = db.scalars(select(Role).order_by(Role.title.asc())).all()
    return [
        RoleOut(
            id=r.id,
            title=r.title,
            level=r.level,
            department_id=r.department_id,
            comp_band_min=r.comp_band_min if can_see_bands else None,
            comp_band_max=r.comp_band_max if can_see_bands else None,
        )
        for r in roles
    ]


@router.post("/org/roles", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
def create_role(
    payload: RoleCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> RoleOut:
    role = Role(**payload.model_dump())
    db.add(role)
    db.flush()
    record_audit(db, action="CREATE", resource_type="role", resource_id=role.id, actor=current_user, diff={"title": role.title, "level": role.level}, request=request)
    db.commit()
    return RoleOut(
        id=role.id,
        title=role.title,
        level=role.level,
        department_id=role.department_id,
        comp_band_min=role.comp_band_min,
        comp_band_max=role.comp_band_max,
    )


@router.get("/org/tree")
def get_org_tree(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if current_user.system_role == SystemRole.CANDIDATE.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_ROLE", "message": "Candidates cannot view internal org chart."})

    employees = db.scalars(
        select(Person)
        .options(selectinload(Person.role), selectinload(Person.department), selectinload(Person.team))
        .where(Person.lifecycle_stage == LifecycleStage.EMPLOYEE.value, Person.status == PersonStatus.ACTIVE.value)
        .order_by(Person.last_name.asc())
    ).all()

    nodes: dict[str, dict[str, Any]] = {}
    for emp in employees:
        nodes[str(emp.id)] = {
            "id": str(emp.id),
            "full_name": emp.full_name,
            "work_email": emp.work_email,
            "role_title": emp.role.title if emp.role else None,
            "department_name": emp.department.name if emp.department else None,
            "team_name": emp.team.name if emp.team else None,
            "manager_id": str(emp.manager_id) if emp.manager_id else None,
            "reports": [],
        }

    roots: list[dict[str, Any]] = []
    for node in nodes.values():
        mgr_id = node["manager_id"]
        if mgr_id and mgr_id in nodes:
            nodes[mgr_id]["reports"].append(node)
        else:
            roots.append(node)

    return {"roots": roots, "total_employees": len(employees)}


@router.get("/skills", response_model=list[SkillOut])
def list_skills(_current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[SkillOut]:
    skills = db.scalars(select(Skill).order_by(Skill.name.asc())).all()
    return [SkillOut(id=s.id, name=s.name, category=s.category) for s in skills]


@router.post("/skills", response_model=SkillOut, status_code=status.HTTP_201_CREATED)
def create_skill(
    payload: SkillCreate,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> SkillOut:
    skill = Skill(name=payload.name.strip(), category=payload.category.strip())
    db.add(skill)
    db.commit()
    db.refresh(skill)
    return SkillOut(id=skill.id, name=skill.name, category=skill.category)
