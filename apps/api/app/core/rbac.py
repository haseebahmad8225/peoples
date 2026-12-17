"""Role-based access control (RBAC) and least-privilege org-hierarchy scoping."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.core import Person, SystemRole, User

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHENTICATED", "message": "Missing bearer token."},
        )
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(payload["sub"])
    except (ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_TOKEN", "message": "Invalid or expired access token."},
        ) from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "USER_INACTIVE", "message": "User account is inactive or does not exist."},
        )
    return user


def require_roles(*allowed_roles: SystemRole | str) -> Callable[[User], User]:
    allowed = {r.value if isinstance(r, SystemRole) else str(r) for r in allowed_roles}

    def dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.system_role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "FORBIDDEN_ROLE",
                    "message": f"Role '{current_user.system_role}' is not permitted for this action.",
                },
            )
        return current_user

    return dependency


def get_manager_report_ids(db: Session, manager_person_id: uuid.UUID) -> set[uuid.UUID]:
    """Resolve direct (and optionally indirect subtree) reports for a manager using a recursive CTE."""
    settings = get_settings()
    if not settings.manager_scope_subtree:
        rows = db.scalars(
            select(Person.id).where(Person.manager_id == manager_person_id, Person.lifecycle_stage == "employee")
        ).all()
        return set(rows)

    cte_sql = text(
        """
        WITH RECURSIVE report_tree AS (
            SELECT id, manager_id
            FROM people
            WHERE manager_id = :manager_id AND lifecycle_stage = 'employee'
            UNION ALL
            SELECT p.id, p.manager_id
            FROM people p
            INNER JOIN report_tree rt ON p.manager_id = rt.id
            WHERE p.lifecycle_stage = 'employee'
        )
        SELECT id FROM report_tree;
        """
    )
    rows = db.execute(cte_sql, {"manager_id": str(manager_person_id)}).scalars().all()
    return {uuid.UUID(str(row)) for row in rows}


def get_accessible_person_ids(db: Session, user: User) -> set[uuid.UUID] | None:
    """Return None if unrestricted (Admin/HR), or a strict set of accessible Person IDs."""
    if user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value):
        return None
    if user.system_role == SystemRole.MANAGER.value:
        reports = get_manager_report_ids(db, user.person_id)
        reports.add(user.person_id)
        return reports
    return {user.person_id}


def can_view_person_profile(db: Session, user: User, target_person_id: uuid.UUID) -> bool:
    if user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value):
        return True
    if user.person_id == target_person_id:
        return True
    if user.system_role == SystemRole.MANAGER.value:
        return target_person_id in get_manager_report_ids(db, user.person_id)
    return False


def allowed_sensitive_fields(db: Session, user: User, target_person_id: uuid.UUID) -> set[str]:
    """Return which decrypted sensitive fields a caller may read for target_person_id."""
    if user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value):
        return {
            "personal_email",
            "phone",
            "home_address",
            "date_of_birth",
            "national_id",
            "bank_details",
            "emergency_contact",
            "compensation",
        }
    if user.person_id == target_person_id:
        return {
            "personal_email",
            "phone",
            "home_address",
            "date_of_birth",
            "bank_details",
            "emergency_contact",
            "compensation",
        }
    if user.system_role == SystemRole.MANAGER.value and target_person_id in get_manager_report_ids(db, user.person_id):
        # Managers see emergency contact & compensation for their reports only — never SSN/DOB/bank
        return {"emergency_contact", "compensation"}
    return set()


def get_role_permissions(role: str) -> list[str]:
    mapping: dict[str, list[str]] = {
        SystemRole.ADMIN.value: [
            "people:read_all",
            "people:write_all",
            "people:transition",
            "org:manage",
            "documents:all",
            "audit:read",
            "audit:verify",
            "privacy:admin",
        ],
        SystemRole.HR.value: [
            "people:read_all",
            "people:write_all",
            "people:transition",
            "org:manage",
            "documents:all",
            "audit:read",
            "audit:verify",
            "privacy:approve",
        ],
        SystemRole.MANAGER.value: [
            "people:read_reports",
            "org:read",
            "documents:read_own",
            "privacy:self",
        ],
        SystemRole.EMPLOYEE.value: [
            "people:read_directory",
            "people:read_self",
            "people:edit_self_contact",
            "org:read",
            "documents:read_own",
            "privacy:self",
        ],
        SystemRole.CANDIDATE.value: [
            "people:read_self",
            "people:edit_self_contact",
            "documents:read_own",
            "privacy:self",
        ],
    }
    return mapping.get(role, [])
