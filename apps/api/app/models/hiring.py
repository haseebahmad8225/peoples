"""Phase 5 Hiring models: Job Postings, ATS Applications, Interview Schedules, and Structured Scorecards."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class JobPosting(Base):
    __tablename__ = "job_postings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False
    )
    department_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False
    )
    hiring_manager_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    required_skills: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    location: Mapped[str] = mapped_column(String(120), default="San Francisco / Hybrid", nullable=False)
    employment_type: Mapped[str] = mapped_column(String(32), default="full_time", nullable=False)
    salary_band_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_band_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # draft | open | paused | closed
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False, index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    role = relationship("Role", foreign_keys=[role_id])
    department = relationship("Department", foreign_keys=[department_id])
    hiring_manager = relationship("Person", foreign_keys=[hiring_manager_id])
    applications: Mapped[list["Application"]] = relationship(
        "Application", back_populates="job_posting", cascade="all, delete-orphan"
    )


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_posting_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job_postings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    candidate_person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="CASCADE"), nullable=False, index=True
    )
    resume_document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    # applied | screening | interview | offer | hired | rejected | withdrawn
    stage: Mapped[str] = mapped_column(String(32), default="applied", nullable=False, index=True)
    stage_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Anonymized resume & AI matching suggestion (strictly advisory)
    anonymized_resume_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    anonymization_report: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ai_match_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_match_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_match_rubric: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    # Human decision audit metadata (required for offer, hired, rejected)
    decision_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    job_posting: Mapped["JobPosting"] = relationship("JobPosting", back_populates="applications")
    candidate = relationship("Person", foreign_keys=[candidate_person_id])
    resume_document = relationship("Document", foreign_keys=[resume_document_id])
    interviews: Mapped[list["InterviewSchedule"]] = relationship(
        "InterviewSchedule", back_populates="application", cascade="all, delete-orphan"
    )
    scorecards: Mapped[list["InterviewScorecard"]] = relationship(
        "InterviewScorecard", back_populates="application", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("job_posting_id", "candidate_person_id", name="uq_application_job_candidate"),)


class InterviewSchedule(Base):
    __tablename__ = "interview_schedules"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage_name: Mapped[str] = mapped_column(String(120), nullable=False)
    scheduled_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    location_or_link: Mapped[str] = mapped_column(String(255), default="Video Room — PeopleOS Meet", nullable=False)
    interviewer_person_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    # scheduled | completed | cancelled
    status: Mapped[str] = mapped_column(String(32), default="scheduled", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    application: Mapped["Application"] = relationship("Application", back_populates="interviews")
    scorecards: Mapped[list["InterviewScorecard"]] = relationship(
        "InterviewScorecard", back_populates="interview_schedule", cascade="all, delete-orphan"
    )


class InterviewScorecard(Base):
    __tablename__ = "interview_scorecards"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    interview_schedule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interview_schedules.id", ondelete="CASCADE"), nullable=False, index=True
    )
    application_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    interviewer_person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # [{"criterion": "Technical Depth", "score": 5, "notes": "..."}]
    rubric_scores: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    overall_rating: Mapped[int] = mapped_column(Integer, nullable=False)
    # strong_yes | yes | no | strong_no
    recommendation: Mapped[str] = mapped_column(String(24), nullable=False)
    strengths: Mapped[str] = mapped_column(Text, nullable=False)
    concerns: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    interview_schedule: Mapped["InterviewSchedule"] = relationship("InterviewSchedule", back_populates="scorecards")
    application: Mapped["Application"] = relationship("Application", back_populates="scorecards")
    interviewer = relationship("Person", foreign_keys=[interviewer_person_id])

    __table_args__ = (
        UniqueConstraint("interview_schedule_id", "interviewer_person_id", name="uq_scorecard_interview_interviewer"),
        CheckConstraint("overall_rating >= 1 AND overall_rating <= 5", name="ck_scorecard_rating_range"),
    )
