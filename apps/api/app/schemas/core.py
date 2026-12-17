"""Pydantic v2 request and response schemas for Core PeopleOS endpoints."""

from __future__ import annotations

from datetime import date, datetime
import uuid
from typing import Any

from pydantic import BaseModel, EmailStr, Field


# --- Auth ---
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    system_role: str = "candidate"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class UserSummary(BaseModel):
    id: uuid.UUID
    person_id: uuid.UUID
    email: str
    system_role: str
    first_name: str
    last_name: str
    lifecycle_stage: str
    permissions: list[str]


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserSummary


# --- Org & Skills ---
class DepartmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=32)
    parent_department_id: uuid.UUID | None = None
    head_person_id: uuid.UUID | None = None


class DepartmentOut(BaseModel):
    id: uuid.UUID
    name: str
    code: str
    parent_department_id: uuid.UUID | None
    head_person_id: uuid.UUID | None
    created_at: datetime


class TeamCreate(BaseModel):
    department_id: uuid.UUID
    name: str = Field(min_length=2, max_length=120)
    manager_person_id: uuid.UUID | None = None


class TeamOut(BaseModel):
    id: uuid.UUID
    department_id: uuid.UUID
    department_name: str | None = None
    name: str
    manager_person_id: uuid.UUID | None
    manager_name: str | None = None
    headcount: int
    privacy_eligible: bool


class RoleCreate(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    level: str = Field(min_length=1, max_length=32)
    department_id: uuid.UUID
    comp_band_min: int | None = None
    comp_band_max: int | None = None


class RoleOut(BaseModel):
    id: uuid.UUID
    title: str
    level: str
    department_id: uuid.UUID
    comp_band_min: int | None = None
    comp_band_max: int | None = None


class SkillCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    category: str = "technical"


class SkillOut(BaseModel):
    id: uuid.UUID
    name: str
    category: str


class PersonSkillIn(BaseModel):
    skill_id: uuid.UUID
    proficiency_level: int = Field(ge=1, le=5)
    source: str = "self_reported"


class PersonSkillOut(BaseModel):
    id: uuid.UUID
    skill_id: uuid.UUID
    skill_name: str
    category: str
    proficiency_level: int
    source: str


# --- People ---
class SensitivePIIPayload(BaseModel):
    personal_email: str | None = None
    phone: str | None = None
    home_address: str | None = None
    date_of_birth: str | None = None
    national_id: str | None = None
    bank_details: dict[str, Any] | None = None
    emergency_contact: dict[str, Any] | None = None
    compensation: dict[str, Any] | None = None


class PersonCreate(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    work_email: EmailStr | None = None
    lifecycle_stage: str = "candidate"
    status: str = "active"
    role_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    manager_id: uuid.UUID | None = None
    hire_date: date | None = None
    sensitive: SensitivePIIPayload | None = None


class PersonUpdate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    work_email: EmailStr | None = None
    status: str | None = None
    role_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    manager_id: uuid.UUID | None = None
    hire_date: date | None = None
    sensitive: SensitivePIIPayload | None = None


class PersonTransitionRequest(BaseModel):
    target_stage: str
    decision_reason: str = Field(min_length=5, max_length=1000)
    effective_date: date | None = None
    role_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    manager_id: uuid.UUID | None = None


class PersonOut(BaseModel):
    id: uuid.UUID
    lifecycle_stage: str
    status: str
    first_name: str
    last_name: str
    full_name: str
    work_email: str | None
    role_id: uuid.UUID | None
    role_title: str | None = None
    department_id: uuid.UUID | None
    department_name: str | None = None
    team_id: uuid.UUID | None
    team_name: str | None = None
    manager_id: uuid.UUID | None
    manager_name: str | None = None
    hire_date: date | None
    termination_date: date | None
    anonymized_at: datetime | None
    can_view_sensitive: bool = False
    sensitive: dict[str, Any] | None = None
    skills: list[PersonSkillOut] = []


class PaginatedPeople(BaseModel):
    items: list[PersonOut]
    total: int
    page: int
    page_size: int


# --- Documents ---
class DocumentOut(BaseModel):
    id: uuid.UUID
    owner_person_id: uuid.UUID | None
    category: str
    title: str
    mime_type: str
    size_bytes: int
    sha256_checksum: str
    is_encrypted: bool
    retention_until: date | None
    created_at: datetime


# --- Audit Logs ---
class AuditLogOut(BaseModel):
    id: int
    occurred_at: datetime
    actor_user_id: uuid.UUID | None
    actor_role: str
    action: str
    resource_type: str
    resource_id: str
    target_person_id: uuid.UUID | None
    ip_address: str | None
    request_id: str | None
    diff_redacted: dict[str, Any]
    prev_hash: str
    entry_hash: str


class PaginatedAuditLogs(BaseModel):
    items: list[AuditLogOut]
    total: int
    page: int
    page_size: int


class AuditVerifyResponse(BaseModel):
    valid: bool
    checked_count: int
    broken_at_id: int | None


# --- Privacy & Retention ---
class RetentionPolicyIn(BaseModel):
    entity_type: str
    lifecycle_stage: str
    retention_days: int = Field(ge=1)
    action: str = "anonymize"
    is_active: bool = True


class RetentionPolicyOut(RetentionPolicyIn):
    id: uuid.UUID
    updated_at: datetime


class PrivacyRequestCreate(BaseModel):
    person_id: uuid.UUID | None = None
    request_type: str = Field(pattern="^(export|delete)$")
    notes: str | None = None


class PrivacyRequestOut(BaseModel):
    id: uuid.UUID
    person_id: uuid.UUID
    person_name: str | None = None
    request_type: str
    status: str
    requested_by_user_id: uuid.UUID
    approved_by_user_id: uuid.UUID | None
    export_document_id: uuid.UUID | None
    notes: str | None
    created_at: datetime
    completed_at: datetime | None
