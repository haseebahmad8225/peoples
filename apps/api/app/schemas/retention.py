"""Pydantic v2 schemas for Phase 6 Retention Analytics endpoints."""

from __future__ import annotations

from datetime import date, datetime
import uuid
from typing import Any

from pydantic import BaseModel, Field


# --- Pulse Surveys ---
class PulseQuestionIn(BaseModel):
    id: str = Field(min_length=1, max_length=32)
    text: str = Field(min_length=5, max_length=300)
    scale: int = Field(default=5, ge=3, le=10)


class PulseSurveyCreate(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    description: str | None = None
    questions: list[PulseQuestionIn] = Field(min_length=1)
    closes_at: datetime | None = None
    is_anonymous: bool = True
    min_group_size: int = Field(default=5, ge=5)


class PulseRespondRequest(BaseModel):
    answers: dict[str, int] = Field(min_length=1)


class PulseSurveyOut(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    questions: list[dict[str, Any]]
    status: str
    opens_at: datetime
    closes_at: datetime | None
    is_anonymous: bool
    min_group_size: int
    total_responses: int = 0
    caller_has_responded: bool = False


class TeamPulseResultOut(BaseModel):
    team_id: uuid.UUID
    team_name: str
    response_count: int
    suppressed: bool
    suppression_reason: str | None = None
    avg_sentiment: float | None = None
    question_averages: dict[str, float] = Field(default_factory=dict)


class PulseSurveyResultsOut(BaseModel):
    survey_id: uuid.UUID
    title: str
    min_group_size: int
    total_responses: int
    teams: list[TeamPulseResultOut]


# --- Stay & Exit Interviews ---
class StayExitInterviewCreate(BaseModel):
    person_id: uuid.UUID
    interview_type: str = Field(pattern="^(stay|exit)$")
    conducted_at: date
    primary_drivers: list[str] = Field(default_factory=list)
    structured_notes: str = Field(min_length=10, max_length=5000)
    themes: list[str] = Field(default_factory=list)
    attrition_reason_category: str | None = None


class StayExitInterviewOut(BaseModel):
    id: uuid.UUID
    person_id: uuid.UUID
    person_name: str
    interview_type: str
    interviewer_person_id: uuid.UUID
    interviewer_name: str
    conducted_at: date
    primary_drivers: list[str]
    structured_notes: str | None = None
    themes: list[str]
    attrition_reason_category: str | None
    created_at: datetime


class InterviewThemesOut(BaseModel):
    suppressed: bool
    suppression_reason: str | None = None
    interview_count: int
    top_themes: list[dict[str, Any]] = Field(default_factory=list)


# --- Team Attrition-Risk Dashboard ---
class TeamAttritionCardOut(BaseModel):
    team_id: uuid.UUID
    team_name: str
    department_name: str | None = None
    headcount: int
    suppressed: bool
    suppression_reason: str | None = None
    risk_score: float | None = None
    risk_band: str
    contributing_factors: list[dict[str, Any]] = Field(default_factory=list)
    ai_narrative_insight: str | None = None
    protected_attributes_used: bool = False
    snapshot_date: date | None = None


class AttritionDashboardOut(BaseModel):
    min_group_size: int
    protected_attributes_used: bool = False
    eligible_teams_count: int
    suppressed_teams_count: int
    teams: list[TeamAttritionCardOut]
