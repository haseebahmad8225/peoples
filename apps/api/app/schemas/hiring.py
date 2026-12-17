"""Pydantic v2 schemas for Phase 5 Hiring & ATS endpoints."""

from __future__ import annotations

from datetime import datetime
import uuid
from typing import Any

from pydantic import BaseModel, Field


# --- Job Postings ---
class JobPostingCreate(BaseModel):
    role_id: uuid.UUID
    department_id: uuid.UUID
    hiring_manager_id: uuid.UUID | None = None
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(min_length=15, max_length=5000)
    required_skills: list[str] = Field(default_factory=list)
    location: str = "San Francisco / Hybrid"
    employment_type: str = "full_time"
    salary_band_min: int | None = None
    salary_band_max: int | None = None
    status: str = Field(default="open", pattern="^(draft|open|paused|closed)$")


class JobPostingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=180)
    description: str | None = None
    required_skills: list[str] | None = None
    location: str | None = None
    status: str | None = Field(default=None, pattern="^(draft|open|paused|closed)$")


class JobPostingOut(BaseModel):
    id: uuid.UUID
    role_id: uuid.UUID
    role_title: str
    department_id: uuid.UUID
    department_name: str
    hiring_manager_id: uuid.UUID
    hiring_manager_name: str
    title: str
    description: str
    required_skills: list[str]
    location: str
    employment_type: str
    salary_band_min: int | None
    salary_band_max: int | None
    status: str
    applications_count: int = 0
    can_view_pipeline: bool = True
    published_at: datetime | None
    created_at: datetime


# --- Applications & Kanban ---
class ApplyRequest(BaseModel):
    resume_text: str | None = None
    resume_document_id: uuid.UUID | None = None
    # HR/Admin may optionally apply on behalf of an existing candidate person_id
    candidate_person_id: uuid.UUID | None = None


class StageTransitionRequest(BaseModel):
    stage: str = Field(pattern="^(applied|screening|interview|offer|hired|rejected|withdrawn)$")
    stage_order: int = 0
    decision_reason: str | None = Field(default=None, max_length=1000)


class ApplicationOut(BaseModel):
    id: uuid.UUID
    job_posting_id: uuid.UUID
    job_title: str
    candidate_person_id: uuid.UUID
    candidate_name: str
    candidate_stage: str
    resume_document_id: uuid.UUID | None
    stage: str
    stage_order: int
    anonymized_resume_text: str | None
    anonymization_report: dict[str, Any] | None
    ai_match_score: float | None
    ai_match_explanation: str | None
    ai_match_rubric: dict[str, Any] | None
    decision_reason: str | None
    decision_at: datetime | None
    interviews_count: int = 0
    scorecards_count: int = 0
    created_at: datetime
    updated_at: datetime


class KanbanPipelineResponse(BaseModel):
    job: JobPostingOut
    columns: dict[str, list[ApplicationOut]]


# --- Interviews & Blind Scorecards ---
class InterviewCreate(BaseModel):
    stage_name: str = Field(min_length=2, max_length=120)
    scheduled_start: datetime
    scheduled_end: datetime
    location_or_link: str = "Video Room — PeopleOS Meet"
    interviewer_person_ids: list[uuid.UUID] = Field(min_length=1)


class InterviewUpdate(BaseModel):
    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    location_or_link: str | None = None
    status: str | None = Field(default=None, pattern="^(scheduled|completed|cancelled)$")


class InterviewOut(BaseModel):
    id: uuid.UUID
    application_id: uuid.UUID
    stage_name: str
    scheduled_start: datetime
    scheduled_end: datetime
    location_or_link: str
    interviewer_person_ids: list[str]
    interviewer_names: list[str]
    status: str
    scorecards_submitted: int = 0


class RubricScoreItem(BaseModel):
    criterion: str = Field(min_length=2, max_length=120)
    score: int = Field(ge=1, le=5)
    notes: str | None = None


class ScorecardCreate(BaseModel):
    rubric_scores: list[RubricScoreItem] = Field(min_length=1)
    overall_rating: int = Field(ge=1, le=5)
    recommendation: str = Field(pattern="^(strong_yes|yes|no|strong_no)$")
    strengths: str = Field(min_length=5, max_length=2000)
    concerns: str | None = Field(default=None, max_length=2000)


class ScorecardOut(BaseModel):
    id: uuid.UUID
    interview_schedule_id: uuid.UUID
    application_id: uuid.UUID
    interviewer_person_id: uuid.UUID
    interviewer_name: str
    rubric_scores: list[dict[str, Any]]
    overall_rating: int
    recommendation: str
    strengths: str
    concerns: str | None
    submitted_at: datetime


class ScorecardsListResponse(BaseModel):
    blind_mode_locked: bool
    blind_mode_message: str | None = None
    items: list[ScorecardOut]
