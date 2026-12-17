"""Anonymized resume-to-role matching service via the single provider-agnostic LLMService."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.core import User
from app.models.hiring import Application
from app.services.hiring.anonymizer import anonymize_resume
from app.services.llm import get_llm_service


def match_application_resume(
    db: Session,
    *,
    application: Application,
    raw_resume_text: str | None = None,
    actor: User | None = None,
) -> Application:
    """Anonymize candidate resume and run provider-agnostic LLM role matching with visible explanation."""
    candidate = application.candidate
    job = application.job_posting

    source_text = raw_resume_text
    if not source_text and application.resume_document and application.resume_document.extracted_text:
        source_text = application.resume_document.extracted_text
    if not source_text:
        # Fallback to verified non-identifying skill names on candidate profile if no text resume uploaded
        skill_names = [ps.skill.name for ps in (candidate.skills or []) if ps.skill]
        source_text = f"Candidate skills profile: {', '.join(skill_names)}" if skill_names else "No resume text provided."

    anonymized_text, report = anonymize_resume(
        source_text,
        first_name=candidate.first_name if candidate else None,
        last_name=candidate.last_name if candidate else None,
    )

    # Strict allowlist payload: ONLY job requirements + anonymized resume text (zero PII or protected attributes)
    payload = {
        "job_title": job.title if job else "",
        "required_skills": list(job.required_skills or []) if job else [],
        "job_description": (job.description or "")[:1200] if job else "",
        "anonymized_resume_text": anonymized_text[:4000],
    }

    llm = get_llm_service()
    suggestion = llm.suggest(
        task="resume_match",
        system_prompt=(
            "You are assisting a hiring team by comparing an ANONYMIZED resume against required job skills. "
            "Provide an objective 0-100 alignment score and written explanation strictly referencing technical/role skills. "
            "Never infer age, gender, race, or protected attributes. Humans make all hiring decisions."
        ),
        payload=payload,
        db=db,
        actor=actor,
        resource_type="application_resume_match",
        resource_id=application.id,
        target_person_id=application.candidate_person_id,
    )

    meta = suggestion.metadata or {}
    score = float(meta.get("score", round(suggestion.confidence * 100, 1)))
    matched_skills = list(meta.get("matched_skills", []))
    missing_skills = list(meta.get("missing_skills", []))

    application.anonymized_resume_text = anonymized_text
    application.anonymization_report = report
    application.ai_match_score = score
    application.ai_match_explanation = (
        f"{suggestion.suggestion} {suggestion.reasoning} "
        "Note: AI suggestion only — humans make all hiring decisions."
    )
    application.ai_match_rubric = {
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "confidence": suggestion.confidence,
        "provider": suggestion.provider,
        "model": suggestion.model,
        "protected_attributes_used": False,
        "requires_human_decision": True,
    }
    db.flush()
    return application
