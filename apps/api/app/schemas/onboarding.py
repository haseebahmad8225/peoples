"""Pydantic v2 schemas for Phase 3 Onboarding & Admin endpoints."""

from __future__ import annotations

from datetime import date, datetime
import uuid
from typing import Any

from pydantic import BaseModel, Field


# --- Offers & E-Signature ---
class OfferCreate(BaseModel):
    person_id: uuid.UUID
    application_id: uuid.UUID | None = None
    role_id: uuid.UUID
    department_id: uuid.UUID
    team_id: uuid.UUID | None = None
    manager_id: uuid.UUID | None = None
    compensation: dict[str, Any] = Field(default_factory=lambda: {"currency": "USD", "base_salary": 150000})
    start_date: date
    expires_days: int = Field(default=14, ge=1, le=90)


class OfferSignRequest(BaseModel):
    typed_full_name: str = Field(min_length=2, max_length=160)
    accepted_terms: bool


class OfferConfirmHireRequest(BaseModel):
    decision_reason: str = Field(min_length=5, max_length=1000)


class OfferDeclineRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class OfferOut(BaseModel):
    id: uuid.UUID
    application_id: uuid.UUID | None
    person_id: uuid.UUID
    person_name: str
    person_stage: str
    role_id: uuid.UUID
    role_title: str
    department_id: uuid.UUID
    department_name: str
    team_id: uuid.UUID | None
    team_name: str | None
    manager_id: uuid.UUID | None
    manager_name: str | None
    compensation: dict[str, Any] | None
    start_date: date
    offer_letter_document_id: uuid.UUID | None
    offer_letter_sha256: str | None = None
    offer_letter_preview: str | None = None
    status: str
    sent_at: datetime | None
    expires_at: datetime | None
    signed_at: datetime | None
    confirmed_at: datetime | None
    signature_payload: dict[str, Any] | None
    decline_reason: str | None
    created_at: datetime


# --- Onboarding Checklists & Tasks ---
class ChecklistTemplateItemIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str | None = None
    assignee_role: str = Field(default="employee", pattern="^(employee|manager|hr|it)$")
    due_offset_days: int = Field(default=7, ge=-30, le=180)
    required_document_category: str | None = None
    sort_order: int = 0


class ChecklistTemplateCreate(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    role_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    is_default: bool = False
    items: list[ChecklistTemplateItemIn] = Field(default_factory=list)


class ChecklistTemplateItemOut(ChecklistTemplateItemIn):
    id: uuid.UUID


class ChecklistTemplateOut(BaseModel):
    id: uuid.UUID
    name: str
    role_id: uuid.UUID | None
    department_id: uuid.UUID | None
    is_default: bool
    items: list[ChecklistTemplateItemOut]
    created_at: datetime


class OnboardingTaskCompleteRequest(BaseModel):
    linked_document_id: uuid.UUID | None = None


class OnboardingTaskOut(BaseModel):
    id: uuid.UUID
    person_id: uuid.UUID
    person_name: str
    offer_id: uuid.UUID | None
    title: str
    description: str | None
    assigned_to_person_id: uuid.UUID | None
    assignee_role: str
    required_document_category: str | None
    due_date: date | None
    status: str
    linked_document_id: uuid.UUID | None
    linked_document_title: str | None = None
    completed_at: datetime | None


class OnboardingTasksResponse(BaseModel):
    items: list[OnboardingTaskOut]
    total: int
    completed: int
    progress_pct: float


# --- Compliance ---
class ComplianceItemCreate(BaseModel):
    code: str = Field(min_length=2, max_length=48)
    title: str = Field(min_length=2, max_length=200)
    item_type: str = Field(pattern="^(certification|policy_acknowledgment|training)$")
    policy_document_id: uuid.UUID | None = None
    valid_for_days: int | None = Field(default=None, ge=1)
    required_for_roles: list[str] = Field(default_factory=list)
    is_mandatory: bool = True


class ComplianceItemOut(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    item_type: str
    policy_document_id: uuid.UUID | None
    policy_document_title: str | None = None
    valid_for_days: int | None
    required_for_roles: list[str]
    is_mandatory: bool


class ComplianceCertifyRequest(BaseModel):
    issued_at: date
    expires_at: date | None = None
    evidence_document_id: uuid.UUID | None = None


class PersonComplianceRecordOut(BaseModel):
    id: uuid.UUID
    person_id: uuid.UUID
    person_name: str
    compliance_item_id: uuid.UUID
    item_code: str
    item_title: str
    item_type: str
    policy_document_id: uuid.UUID | None = None
    policy_document_title: str | None = None
    status: str
    acknowledged_at: datetime | None
    issued_at: date | None
    expires_at: date | None
    days_until_expiry: int | None = None
    evidence_document_id: uuid.UUID | None
    evidence_document_title: str | None = None


# --- Policy Q&A ---
class PolicyQARequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


class PolicyCitation(BaseModel):
    document_id: str
    title: str
    chunk_index: int
    excerpt: str


class PolicyQAMessageOut(BaseModel):
    id: uuid.UUID
    question: str
    answer: str
    citations: list[PolicyCitation]
    confidence: float
    grounded_only: bool
    llm_provider: str
    llm_model: str
    disclaimer: str = "Informational guidance grounded strictly in uploaded HR policies. Confirm binding exceptions with HR."
    created_at: datetime
