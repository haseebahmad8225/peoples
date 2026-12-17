"""Phase 6 Retention Analytics models: Anonymous Pulse Surveys, Encrypted Stay/Exit Interviews, and Team Attrition Snapshots."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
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

from app.core.crypto import EncryptedString
from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PulseSurvey(Base):
    __tablename__ = "pulse_surveys"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # [{"id": "q1", "text": "My workload feels sustainable.", "scale": 5}]
    questions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    # draft | open | closed
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False, index=True)
    opens_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_anonymous: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    min_group_size: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    responses: Mapped[list["PulseResponse"]] = relationship(
        "PulseResponse", back_populates="survey", cascade="all, delete-orphan"
    )

    __table_args__ = (CheckConstraint("min_group_size >= 5", name="ck_pulse_min_group_size"),)


class PulseResponse(Base):
    """Anonymous pulse survey submission — intentionally stores NO person_id, only an HMAC respondent_hash."""

    __tablename__ = "pulse_responses"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    survey_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pulse_surveys.id", ondelete="CASCADE"), nullable=False, index=True
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    respondent_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    answers: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict, nullable=False)
    sentiment_score: Mapped[float] = mapped_column(Float, nullable=False)  # 0.0..1.0
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    survey: Mapped["PulseSurvey"] = relationship("PulseSurvey", back_populates="responses")
    team = relationship("Team", foreign_keys=[team_id])

    __table_args__ = (UniqueConstraint("survey_id", "respondent_hash", name="uq_pulse_survey_respondent"),)


class StayExitInterview(Base):
    __tablename__ = "stay_exit_interviews"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # stay | exit
    interview_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    interviewer_person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="RESTRICT"), nullable=False
    )
    conducted_at: Mapped[date] = mapped_column(Date, nullable=False)
    primary_drivers: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    structured_notes_enc: Mapped[str | None] = mapped_column(EncryptedString, nullable=True)
    themes: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    attrition_reason_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    person = relationship("Person", foreign_keys=[person_id])
    interviewer = relationship("Person", foreign_keys=[interviewer_person_id])


class TeamAttritionSnapshot(Base):
    __tablename__ = "team_attrition_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    headcount: Mapped[int] = mapped_column(Integer, nullable=False)
    eligible_for_display: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Null whenever headcount < 5 (suppressed_privacy)
    risk_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    # low | moderate | elevated | suppressed_privacy
    risk_band: Mapped[str] = mapped_column(String(32), default="suppressed_privacy", nullable=False)
    contributing_factors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    ai_narrative_insight: Mapped[str | None] = mapped_column(Text, nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    team = relationship("Team", foreign_keys=[team_id])

    __table_args__ = (UniqueConstraint("team_id", "snapshot_date", name="uq_team_attrition_snapshot_date"),)
