"""Grounded HR Policy Q&A Assistant FastAPI router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rbac import require_roles
from app.models.core import SystemRole, User
from app.models.onboarding import PolicyQAMessage
from app.schemas.onboarding import PolicyCitation, PolicyQAMessageOut, PolicyQARequest
from app.services.onboarding.policy_qa import ask_policy_question

router = APIRouter(prefix="/policy-qa", tags=["HR Policy Q&A"])


def _serialize_msg(msg: PolicyQAMessage) -> PolicyQAMessageOut:
    return PolicyQAMessageOut(
        id=msg.id,
        question=msg.question,
        answer=msg.answer,
        citations=[PolicyCitation(**c) for c in (msg.citations or [])],
        confidence=msg.confidence,
        grounded_only=msg.grounded_only,
        llm_provider=msg.llm_provider,
        llm_model=msg.llm_model,
        created_at=msg.created_at,
    )


@router.post("/ask", response_model=PolicyQAMessageOut, status_code=status.HTTP_201_CREATED)
def ask_policy(
    payload: PolicyQARequest,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER, SystemRole.EMPLOYEE)),
    db: Session = Depends(get_db),
) -> PolicyQAMessageOut:
    msg = ask_policy_question(db, user=current_user, question=payload.question)
    db.commit()
    return _serialize_msg(msg)


@router.get("/history", response_model=list[PolicyQAMessageOut])
def policy_qa_history(
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER, SystemRole.EMPLOYEE)),
    db: Session = Depends(get_db),
) -> list[PolicyQAMessageOut]:
    rows = db.scalars(
        select(PolicyQAMessage)
        .where(PolicyQAMessage.user_id == current_user.id)
        .order_by(PolicyQAMessage.created_at.desc())
        .limit(30)
    ).all()
    return [_serialize_msg(r) for r in rows]
