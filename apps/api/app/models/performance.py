"""Phase 4 Performance models: Review Cycles, Goals/OKRs, Continuous Feedback, Encrypted 1:1 Notes, and Performance Reviews."""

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


class ReviewCycle(Base):
    __tablename__ = "review_cycles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(140), unique=True, nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    self_review_due: Mapped[date] = mapped_column(Date, nullable=False)
    manager_review_due: Mapped[date] = mapped_column(Date, nullable=False)
    # draft | open | calibration | closed
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="CASCADE"), nullable=False, index=True
    )
    team_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="SET NULL"), nullable=True, index=True
    )
    parent_goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("goals.id", ondelete="SET NULL"), nullable=True
    )
    cycle_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("review_cycles.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # [{"id": "...", "title": "...", "target": 100, "current": 65, "unit": "%"}]
    key_results: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    progress_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    # draft | active | at_risk | completed | cancelled
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    owner = relationship("Person", foreign_keys=[owner_person_id])
    team = relationship("Team", foreign_keys=[team_id])
    cycle = relationship("ReviewCycle", foreign_keys=[cycle_id])


class FeedbackEntry(Base):
    __tablename__ = "feedback_entries"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    from_person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="CASCADE"), nullable=False, index=True
    )
    to_person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # private_to_manager | shared_with_recipient | public_team
    visibility: Mapped[str] = mapped_column(String(32), default="shared_with_recipient", nullable=False)
    # praise | constructive | coaching
    category: Mapped[str] = mapped_column(String(32), default="praise", nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    linked_goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("goals.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    from_person = relationship("Person", foreign_keys=[from_person_id])
    to_person = relationship("Person", foreign_keys=[to_person_id])
    linked_goal = relationship("Goal", foreign_keys=[linked_goal_id])


class OneOnOneNote(Base):
    __tablename__ = "one_on_one_notes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    manager_person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="CASCADE"), nullable=False, index=True
    )
    meeting_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    agenda_items: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    shared_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Strictly AES-256-GCM encrypted and visible ONLY to the authoring manager (or Admin)
    manager_private_notes_enc: Mapped[str | None] = mapped_column(EncryptedString, nullable=True)
    action_items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    manager = relationship("Person", foreign_keys=[manager_person_id])
    report = relationship("Person", foreign_keys=[report_person_id])


class PerformanceReview(Base):
    __tablename__ = "performance_reviews"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("review_cycles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject_person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="CASCADE"), nullable=False, index=True
    )
    manager_person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # not_started | self_submitted | ai_draft_ready | manager_editing | approved | shared_with_employee | acknowledged
    status: Mapped[str] = mapped_column(String(32), default="not_started", nullable=False, index=True)
    self_assessment: Mapped[str | None] = mapped_column(Text, nullable=True)

    # AI Suggestion stored separately from manager's final human-edited review
    ai_draft_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_draft_reasoning: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ai_draft_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    manager_final_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    manager_edited_from_draft: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    promotion_recommended: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    shared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    employee_acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    cycle = relationship("ReviewCycle", foreign_keys=[cycle_id])
    subject = relationship("Person", foreign_keys=[subject_person_id])
    manager = relationship("Person", foreign_keys=[manager_person_id])

    __table_args__ = (
        UniqueConstraint("cycle_id", "subject_person_id", name="uq_review_cycle_subject"),
        CheckConstraint("rating IS NULL OR (rating >= 1 AND rating <= 5)", name="ck_review_rating_range"),
    )
