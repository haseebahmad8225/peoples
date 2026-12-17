"""Pydantic v2 schemas for Phase 4 Performance endpoints."""

from __future__ import annotations

from datetime import date, datetime
import uuid
from typing import Any

from pydantic import BaseModel, Field


# --- Goals / OKRs ---
class KeyResultItem(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    title: str = Field(min_length=2, max_length=200)
    target: float = Field(gt=0)
    current: float = Field(default=0.0, ge=0)
    unit: str = Field(default="%", max_length=24)


class GoalCreate(BaseModel):
    owner_person_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    parent_goal_id: uuid.UUID | None = None
    cycle_id: uuid.UUID | None = None
    title: str = Field(min_length=3, max_length=220)
    description: str | None = None
    key_results: list[KeyResultItem] = Field(default_factory=list)
    status: str = Field(default="active", pattern="^(draft|active|at_risk|completed|cancelled)$")
    due_date: date | None = None


class GoalUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=220)
    description: str | None = None
    key_results: list[KeyResultItem] | None = None
    status: str | None = Field(default=None, pattern="^(draft|active|at_risk|completed|cancelled)$")
    due_date: date | None = None


class GoalOut(BaseModel):
    id: uuid.UUID
    owner_person_id: uuid.UUID
    owner_name: str
    team_id: uuid.UUID | None
    team_name: str | None = None
    parent_goal_id: uuid.UUID | None
    cycle_id: uuid.UUID | None
    title: str
    description: str | None
    key_results: list[dict[str, Any]]
    progress_pct: float
    status: str
    due_date: date | None
    updated_at: datetime


# --- Continuous Feedback ---
class FeedbackCreate(BaseModel):
    to_person_id: uuid.UUID
    visibility: str = Field(default="shared_with_recipient", pattern="^(private_to_manager|shared_with_recipient|public_team)$")
    category: str = Field(default="praise", pattern="^(praise|constructive|coaching)$")
    content: str = Field(min_length=5, max_length=2000)
    linked_goal_id: uuid.UUID | None = None


class FeedbackOut(BaseModel):
    id: uuid.UUID
    from_person_id: uuid.UUID
    from_person_name: str
    to_person_id: uuid.UUID
    to_person_name: str
    visibility: str
    category: str
    content: str
    linked_goal_id: uuid.UUID | None
    linked_goal_title: str | None = None
    created_at: datetime


# --- 1:1 Notes ---
class ActionItem(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    text: str = Field(min_length=1, max_length=300)
    done: bool = False


class OneOnOneCreate(BaseModel):
    report_person_id: uuid.UUID | None = None
    meeting_date: date
    agenda_items: list[str] = Field(default_factory=list)
    shared_notes: str | None = None
    manager_private_notes: str | None = None
    action_items: list[ActionItem] = Field(default_factory=list)


class OneOnOneUpdate(BaseModel):
    agenda_items: list[str] | None = None
    shared_notes: str | None = None
    manager_private_notes: str | None = None
    action_items: list[ActionItem] | None = None


class OneOnOneOut(BaseModel):
    id: uuid.UUID
    manager_person_id: uuid.UUID
    manager_name: str
    report_person_id: uuid.UUID
    report_name: str
    meeting_date: date
    agenda_items: list[str]
    shared_notes: str | None
    can_view_private_notes: bool
    manager_private_notes: str | None = None
    action_items: list[dict[str, Any]]
    updated_at: datetime


# --- Review Cycles & Performance Reviews ---
class ReviewCycleCreate(BaseModel):
    name: str = Field(min_length=3, max_length=140)
    period_start: date
    period_end: date
    self_review_due: date
    manager_review_due: date
    open_immediately: bool = True


class ReviewCycleOut(BaseModel):
    id: uuid.UUID
    name: str
    period_start: date
    period_end: date
    self_review_due: date
    manager_review_due: date
    status: str
    reviews_count: int = 0
    created_at: datetime


class SelfAssessmentRequest(BaseModel):
    self_assessment: str = Field(min_length=15, max_length=5000)


class ManagerReviewEditRequest(BaseModel):
    manager_final_summary: str = Field(min_length=20, max_length=5000)
    rating: int = Field(ge=1, le=5)
    promotion_recommended: bool = False


class PerformanceReviewOut(BaseModel):
    id: uuid.UUID
    cycle_id: uuid.UUID
    cycle_name: str
    subject_person_id: uuid.UUID
    subject_name: str
    manager_person_id: uuid.UUID
    manager_name: str
    status: str
    self_assessment: str | None
    # AI draft fields hidden from subject employee — shown strictly to manager/HR/Admin
    ai_draft_summary: str | None = None
    ai_draft_reasoning: dict[str, Any] | None = None
    ai_draft_generated_at: datetime | None = None
    manager_final_summary: str | None = None
    manager_edited_from_draft: bool
    rating: int | None = None
    promotion_recommended: bool = False
    approved_at: datetime | None = None
    shared_at: datetime | None = None
    employee_acknowledged_at: datetime | None = None
    updated_at: datetime
