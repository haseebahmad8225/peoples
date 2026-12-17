"""Performance service helpers: OKR progress calculation, AI review draft generation, and human-edit verification."""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.core import User
from app.models.performance import FeedbackEntry, Goal, OneOnOneNote, PerformanceReview
from app.services.llm import get_llm_service


def compute_goal_progress(key_results: list[dict[str, Any]]) -> float:
    """Compute bounded 0..100 progress percentage across structured key results."""
    if not key_results:
        return 0.0
    ratios: list[float] = []
    for kr in key_results:
        target = float(kr.get("target") or 0)
        current = float(kr.get("current") or 0)
        if target <= 0:
            ratios.append(1.0 if current > 0 else 0.0)
        else:
            ratios.append(max(0.0, min(1.0, current / target)))
    return round((sum(ratios) / len(ratios)) * 100.0, 1)


def _normalize_text(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).lower()


def has_meaningful_manager_edit(ai_draft: str | None, manager_final: str | None) -> bool:
    """Verify the human manager wrote or meaningfully edited the summary (never rubber-stamping raw AI output)."""
    cleaned_final = (manager_final or "").strip()
    if len(cleaned_final) < 20:
        return False
    if not ai_draft:
        return True
    return _normalize_text(cleaned_final) != _normalize_text(ai_draft)


def generate_ai_review_draft(
    db: Session,
    *,
    review: PerformanceReview,
    actor: User,
) -> PerformanceReview:
    """Synthesize strictly non-protected performance signals into an AI draft summary requiring manager edit & approval."""
    goals = db.scalars(
        select(Goal).where(Goal.owner_person_id == review.subject_person_id, Goal.status != "cancelled")
    ).all()
    feedback = db.scalars(
        select(FeedbackEntry)
        .where(FeedbackEntry.to_person_id == review.subject_person_id)
        .order_by(FeedbackEntry.created_at.desc())
        .limit(20)
    ).all()
    one_on_ones = db.scalars(
        select(OneOnOneNote)
        .where(
            OneOnOneNote.report_person_id == review.subject_person_id,
            OneOnOneNote.manager_person_id == review.manager_person_id,
        )
        .order_by(OneOnOneNote.meeting_date.desc())
        .limit(10)
    ).all()

    # Strict allowlist: ONLY non-protected performance work signals — zero DOB/age/gender/race/PII
    payload = {
        "goals": [
            {
                "title": g.title,
                "status": g.status,
                "progress_pct": g.progress_pct,
                "key_results_count": len(g.key_results or []),
            }
            for g in goals
        ],
        "feedback": [
            {"category": f.category, "excerpt": f.content[:240]}
            for f in feedback
        ],
        "shared_one_on_one_notes": [
            {"meeting_date": n.meeting_date.isoformat(), "shared_notes": (n.shared_notes or "")[:240]}
            for n in one_on_ones
            if n.shared_notes
        ],
        "self_assessment": (review.self_assessment or "")[:1200],
    }

    llm = get_llm_service()
    suggestion = llm.suggest(
        task="review_draft",
        system_prompt=(
            "You are assisting a people manager in drafting a balanced performance review summary. "
            "Synthesize ONLY the provided OKR outcomes, feedback, self-assessment, and shared 1:1 notes. "
            "Never infer or reference protected attributes. Clearly indicate that the manager must edit and approve."
        ),
        payload=payload,
        db=db,
        actor=actor,
        resource_type="performance_review",
        resource_id=review.id,
        target_person_id=review.subject_person_id,
    )

    review.ai_draft_summary = suggestion.suggestion
    review.ai_draft_reasoning = {
        "reasoning": suggestion.reasoning,
        "confidence": suggestion.confidence,
        "provider": suggestion.provider,
        "model": suggestion.model,
        "evidence": suggestion.evidence,
        "inputs_used": {
            "goals_count": len(goals),
            "feedback_count": len(feedback),
            "one_on_one_notes_count": len(payload["shared_one_on_one_notes"]),
            "has_self_assessment": bool(review.self_assessment),
        },
        "protected_attributes_used": False,
        "requires_human_edit_and_approval": True,
    }
    review.ai_draft_generated_at = datetime.now(timezone.utc)
    if review.status in ("not_started", "self_submitted", "ai_draft_ready"):
        review.status = "ai_draft_ready"
    # If a previous final summary matched the new draft verbatim, force a fresh human edit
    review.manager_edited_from_draft = has_meaningful_manager_edit(
        review.ai_draft_summary, review.manager_final_summary
    )
    db.flush()
    return review
