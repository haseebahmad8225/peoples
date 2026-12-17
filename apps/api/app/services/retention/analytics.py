"""Privacy-preserving team attrition-risk engine and anonymous pulse deduplication (k-anonymity >= 5)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.core.privacy import apply_complement_suppression, is_group_privacy_eligible
from app.models.core import LifecycleStage, Person, PersonStatus, Team, User
from app.models.performance import Goal, OneOnOneNote
from app.models.retention import PulseResponse, TeamAttritionSnapshot
from app.services.llm import get_llm_service


def compute_respondent_hash(survey_id: uuid.UUID, person_id: uuid.UUID) -> str:
    """Compute keyed HMAC-SHA256 for survey deduplication without storing person_id on PulseResponse."""
    secret = get_settings().blind_index_secret.encode("utf-8")
    msg = f"{survey_id}:{person_id}".encode("utf-8")
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def compute_sentiment_score(answers: dict[str, int], questions: list[dict[str, Any]]) -> float:
    """Normalize 1..scale survey answers into a bounded 0.0..1.0 sentiment score."""
    if not answers:
        return 0.5
    scales = {str(q.get("id")): float(q.get("scale", 5)) for q in (questions or [])}
    normalized: list[float] = []
    for qid, raw_val in answers.items():
        max_scale = max(2.0, scales.get(str(qid), 5.0))
        clamped = max(1.0, min(max_scale, float(raw_val)))
        normalized.append((clamped - 1.0) / (max_scale - 1.0))
    return round(sum(normalized) / len(normalized), 4) if normalized else 0.5


def recompute_team_attrition_snapshots(
    db: Session,
    *,
    actor: User | None = None,
    snapshot_date: date | None = None,
) -> list[TeamAttritionSnapshot]:
    """Recompute team-level attrition risk using ONLY non-protected org signals and strict k-anonymity (n >= 5)."""
    today = snapshot_date or date.today()
    min_size = max(get_settings().min_anonymity_group_size, 5)
    now = datetime.now(timezone.utc)

    teams = db.scalars(select(Team).options(selectinload(Team.department)).order_by(Team.name.asc())).all()
    active_employees = db.scalars(
        select(Person)
        .options(selectinload(Person.role))
        .where(Person.lifecycle_stage == LifecycleStage.EMPLOYEE.value, Person.status == PersonStatus.ACTIVE.value)
    ).all()

    members_by_team: dict[uuid.UUID, list[Person]] = {t.id: [] for t in teams}
    for emp in active_employees:
        if emp.team_id in members_by_team:
            members_by_team[emp.team_id].append(emp)

    # Apply k-anonymity + complement suppression across all teams
    counts_map = {str(tid): len(members) for tid, members in members_by_team.items()}
    suppressed_ids = apply_complement_suppression(counts_map, min_size=min_size)

    llm = get_llm_service()
    snapshots: list[TeamAttritionSnapshot] = []
    thirty_days_ago = today - timedelta(days=30)

    for team in teams:
        members = members_by_team.get(team.id, [])
        headcount = len(members)
        eligible = is_group_privacy_eligible(headcount, min_size) and (str(team.id) not in suppressed_ids)

        existing = db.scalar(
            select(TeamAttritionSnapshot).where(
                TeamAttritionSnapshot.team_id == team.id,
                TeamAttritionSnapshot.snapshot_date == today,
            )
        )

        if not eligible:
            # Strict privacy suppression: NO risk score, NO factors, NO LLM call!
            if existing is None:
                existing = TeamAttritionSnapshot(team_id=team.id, snapshot_date=today, headcount=headcount)
                db.add(existing)
            existing.headcount = headcount
            existing.eligible_for_display = False
            existing.risk_score = None
            existing.risk_band = "suppressed_privacy"
            existing.contributing_factors = []
            existing.ai_narrative_insight = None
            existing.generated_at = now
            snapshots.append(existing)
            continue

        # Strictly non-protected, aggregated team-level organizational signals ONLY
        member_ids = [m.id for m in members]

        # 1. Aggregated Pulse sentiment (only used when >= 5 responses for this team)
        team_pulses = db.scalars(select(PulseResponse).where(PulseResponse.team_id == team.id)).all()
        if len(team_pulses) >= min_size:
            avg_pulse = round(sum(r.sentiment_score for r in team_pulses) / len(team_pulses), 3)
        else:
            avg_pulse = None

        # 2. Recent 1:1 cadence (share of team with a 1:1 note in past 30 days)
        recent_1on1_reports = set(
            db.scalars(
                select(OneOnOneNote.report_person_id).where(
                    OneOnOneNote.report_person_id.in_(member_ids),
                    OneOnOneNote.meeting_date >= thirty_days_ago,
                )
            ).all()
        )
        cadence_ratio = round(len(recent_1on1_reports) / headcount, 3)

        # 3. OKR progress / workload pressure
        team_goals = db.scalars(
            select(Goal).where(Goal.owner_person_id.in_(member_ids), Goal.status != "cancelled")
        ).all()
        at_risk_goals = sum(1 for g in team_goals if g.status == "at_risk" or g.progress_pct < 50.0)
        avg_okr_progress = (
            round(sum(g.progress_pct for g in team_goals) / len(team_goals), 1) if team_goals else 75.0
        )

        # 4. Aggregated comp-band midpoint ratio (never individual, strictly team mean across >= 5)
        band_ratios: list[float] = []
        for m in members:
            sal = (m.compensation_enc or {}).get("base_salary") if isinstance(m.compensation_enc, dict) else None
            if sal and m.role and m.role.comp_band_min and m.role.comp_band_max:
                mid = (m.role.comp_band_min + m.role.comp_band_max) / 2.0
                if mid > 0:
                    band_ratios.append(float(sal) / mid)
        avg_comp_ratio = round(sum(band_ratios) / len(band_ratios), 3) if len(band_ratios) >= min_size else 1.0

        # Composite bounded risk score (0.0 low risk .. 1.0 high risk)
        pulse_component = (1.0 - avg_pulse) if avg_pulse is not None else 0.35
        cadence_component = 1.0 - min(1.0, cadence_ratio * 1.5)
        okr_component = min(1.0, max(0.0, (100.0 - avg_okr_progress) / 100.0))
        comp_component = max(0.0, min(1.0, (1.05 - avg_comp_ratio) * 2.0))

        risk_score = round(
            min(0.95, max(0.08, 0.45 * pulse_component + 0.25 * cadence_component + 0.15 * okr_component + 0.15 * comp_component)),
            2,
        )
        if risk_score < 0.40:
            risk_band = "low"
        elif risk_score <= 0.65:
            risk_band = "moderate"
        else:
            risk_band = "elevated"

        factors: list[dict[str, Any]] = []
        if avg_pulse is not None:
            factors.append(
                {
                    "signal": "team_pulse_sentiment",
                    "impact": "high" if avg_pulse < 0.65 else "low",
                    "direction": "negative" if avg_pulse < 0.65 else "positive",
                    "summary": f"Aggregated team pulse engagement is {round(avg_pulse * 100)}% across {len(team_pulses)} anonymous responses.",
                }
            )
        factors.append(
            {
                "signal": "one_on_one_cadence",
                "impact": "medium" if cadence_ratio < 0.4 else "low",
                "direction": "negative" if cadence_ratio < 0.4 else "positive",
                "summary": f"{round(cadence_ratio * 100)}% of active team members had a documented 1:1 in the past 30 days.",
            }
        )
        factors.append(
            {
                "signal": "okr_workload_alignment",
                "impact": "medium" if at_risk_goals > 0 else "low",
                "direction": "negative" if at_risk_goals > 0 else "positive",
                "summary": f"Average team OKR progress is {avg_okr_progress}% ({at_risk_goals} objective(s) flagged lagging/at-risk).",
            }
        )

        # Call single provider-agnostic LLMService with strictly non-protected team-level aggregates
        suggestion = llm.suggest(
            task="retention_insight",
            system_prompt=(
                "You are generating an executive retention coaching insight strictly at TEAM level (group size >= 5). "
                "Reference ONLY the provided non-protected organizational signals. Never identify individuals or infer protected attributes."
            ),
            payload={
                "team_name": team.name,
                "headcount": headcount,
                "risk_score": risk_score,
                "risk_band": risk_band,
                "contributing_factors": factors,
            },
            db=db,
            actor=actor,
            resource_type="team_attrition_snapshot",
            resource_id=team.id,
        )

        if existing is None:
            existing = TeamAttritionSnapshot(team_id=team.id, snapshot_date=today, headcount=headcount)
            db.add(existing)
        existing.headcount = headcount
        existing.eligible_for_display = True
        existing.risk_score = risk_score
        existing.risk_band = risk_band
        existing.contributing_factors = factors
        existing.ai_narrative_insight = suggestion.suggestion
        existing.generated_at = now
        snapshots.append(existing)

    db.flush()
    return snapshots
