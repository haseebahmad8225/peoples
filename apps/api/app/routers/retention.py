"""Phase 6 Retention Analytics router: Anonymous Pulse Surveys, Encrypted Stay/Exit Interviews, and Team Attrition Dashboard."""

from __future__ import annotations

from collections import Counter
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.core.audit import record_audit
from app.core.database import get_db
from app.core.privacy import apply_complement_suppression, is_group_privacy_eligible
from app.core.rbac import require_roles
from app.models.core import Person, SystemRole, Team, User
from app.models.retention import PulseResponse, PulseSurvey, StayExitInterview, TeamAttritionSnapshot
from app.schemas.retention import (
    AttritionDashboardOut,
    InterviewThemesOut,
    PulseRespondRequest,
    PulseSurveyCreate,
    PulseSurveyOut,
    PulseSurveyResultsOut,
    StayExitInterviewCreate,
    StayExitInterviewOut,
    TeamAttritionCardOut,
    TeamPulseResultOut,
)
from app.services.retention.analytics import (
    compute_respondent_hash,
    compute_sentiment_score,
    recompute_team_attrition_snapshots,
)

router = APIRouter(prefix="/retention", tags=["Retention Analytics"])

INTERNAL_ROLES = (SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER, SystemRole.EMPLOYEE)


# ---------------------------------------------------------------------------
# Anonymous Pulse Surveys
# ---------------------------------------------------------------------------

@router.get("/surveys", response_model=list[PulseSurveyOut])
def list_surveys(
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> list[PulseSurveyOut]:
    stmt = select(PulseSurvey)
    if current_user.system_role not in (SystemRole.ADMIN.value, SystemRole.HR.value):
        stmt = stmt.where(PulseSurvey.status == "open")
    surveys = db.scalars(stmt.order_by(PulseSurvey.created_at.desc())).all()

    counts = dict(
        db.execute(select(PulseResponse.survey_id, func.count(PulseResponse.id)).group_by(PulseResponse.survey_id)).all()
    )

    out: list[PulseSurveyOut] = []
    for s in surveys:
        r_hash = compute_respondent_hash(s.id, current_user.person_id)
        has_responded = (
            db.scalar(
                select(PulseResponse.id).where(PulseResponse.survey_id == s.id, PulseResponse.respondent_hash == r_hash)
            )
            is not None
        )
        out.append(
            PulseSurveyOut(
                id=s.id,
                title=s.title,
                description=s.description,
                questions=list(s.questions or []),
                status=s.status,
                opens_at=s.opens_at,
                closes_at=s.closes_at,
                is_anonymous=s.is_anonymous,
                min_group_size=max(s.min_group_size, 5),
                total_responses=counts.get(s.id, 0),
                caller_has_responded=has_responded,
            )
        )
    return out


@router.post("/surveys", response_model=PulseSurveyOut, status_code=status.HTTP_201_CREATED)
def create_survey(
    payload: PulseSurveyCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> PulseSurveyOut:
    survey = PulseSurvey(
        title=payload.title.strip(),
        description=payload.description,
        questions=[q.model_dump() for q in payload.questions],
        status="open",
        closes_at=payload.closes_at,
        is_anonymous=payload.is_anonymous,
        min_group_size=max(payload.min_group_size, 5),
    )
    db.add(survey)
    db.flush()
    record_audit(
        db,
        action="CREATE",
        resource_type="pulse_survey",
        resource_id=survey.id,
        actor=current_user,
        diff={"title": survey.title, "min_group_size": survey.min_group_size},
        request=request,
    )
    db.commit()
    return PulseSurveyOut(
        id=survey.id,
        title=survey.title,
        description=survey.description,
        questions=survey.questions,
        status=survey.status,
        opens_at=survey.opens_at,
        closes_at=survey.closes_at,
        is_anonymous=survey.is_anonymous,
        min_group_size=survey.min_group_size,
        total_responses=0,
        caller_has_responded=False,
    )


@router.post("/surveys/{survey_id}/respond", status_code=status.HTTP_201_CREATED)
def respond_to_survey(
    survey_id: uuid.UUID,
    payload: PulseRespondRequest,
    current_user: User = Depends(require_roles(*INTERNAL_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    """Submit an anonymous pulse response using HMAC deduplication (zero person_id stored)."""
    survey = db.get(PulseSurvey, survey_id)
    if survey is None or survey.status != "open":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "SURVEY_NOT_OPEN", "message": "Pulse survey not found or closed."})

    caller_person = db.get(Person, current_user.person_id)
    if caller_person is None or caller_person.team_id is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": "NO_TEAM", "message": "You must belong to a team to submit a pulse survey."})

    r_hash = compute_respondent_hash(survey.id, current_user.person_id)
    existing = db.scalar(
        select(PulseResponse).where(PulseResponse.survey_id == survey.id, PulseResponse.respondent_hash == r_hash)
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"code": "ALREADY_RESPONDED", "message": "You have already submitted an anonymous response to this survey."})

    sentiment = compute_sentiment_score(payload.answers, survey.questions or [])
    resp = PulseResponse(
        survey_id=survey.id,
        team_id=caller_person.team_id,
        respondent_hash=r_hash,
        answers=payload.answers,
        sentiment_score=sentiment,
    )
    db.add(resp)
    db.commit()
    return {"status": "recorded_anonymously", "survey_id": str(survey.id), "stored_person_id": False}


@router.get("/surveys/{survey_id}/results", response_model=PulseSurveyResultsOut)
def get_survey_results(
    survey_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> PulseSurveyResultsOut:
    survey = db.get(PulseSurvey, survey_id)
    if survey is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Survey not found."})

    min_size = max(survey.min_group_size, get_settings().min_anonymity_group_size, 5)
    teams = db.scalars(select(Team).order_by(Team.name.asc())).all()
    if current_user.system_role == SystemRole.MANAGER.value:
        caller_person = db.get(Person, current_user.person_id)
        teams = [t for t in teams if t.manager_person_id == current_user.person_id or (caller_person and t.id == caller_person.team_id)]

    responses = db.scalars(select(PulseResponse).where(PulseResponse.survey_id == survey.id)).all()
    by_team: dict[uuid.UUID, list[PulseResponse]] = {t.id: [] for t in teams}
    for r in responses:
        if r.team_id in by_team:
            by_team[r.team_id].append(r)

    counts_map = {str(tid): len(rows) for tid, rows in by_team.items()}
    suppressed_ids = apply_complement_suppression(counts_map, min_size=min_size) if len(teams) > 1 else {
        gid for gid, cnt in counts_map.items() if cnt < min_size
    }

    team_results: list[TeamPulseResultOut] = []
    for team in teams:
        rows = by_team.get(team.id, [])
        cnt = len(rows)
        is_suppressed = (not is_group_privacy_eligible(cnt, min_size)) or (str(team.id) in suppressed_ids)
        if is_suppressed:
            team_results.append(
                TeamPulseResultOut(
                    team_id=team.id,
                    team_name=team.name,
                    response_count=cnt,
                    suppressed=True,
                    suppression_reason=f"Minimum group size of {min_size} responses required to protect respondent anonymity.",
                    avg_sentiment=None,
                    question_averages={},
                )
            )
        else:
            avg_sent = round(sum(r.sentiment_score for r in rows) / cnt, 3)
            q_avgs: dict[str, float] = {}
            for q in survey.questions or []:
                qid = str(q.get("id"))
                vals = [float(r.answers[qid]) for r in rows if qid in (r.answers or {})]
                if vals:
                    q_avgs[qid] = round(sum(vals) / len(vals), 2)
            team_results.append(
                TeamPulseResultOut(
                    team_id=team.id,
                    team_name=team.name,
                    response_count=cnt,
                    suppressed=False,
                    avg_sentiment=avg_sent,
                    question_averages=q_avgs,
                )
            )

    record_audit(
        db,
        action="READ",
        resource_type="pulse_survey_results",
        resource_id=survey.id,
        actor=current_user,
        diff={"teams_returned": len(team_results)},
        request=request,
    )
    db.commit()
    return PulseSurveyResultsOut(
        survey_id=survey.id,
        title=survey.title,
        min_group_size=min_size,
        total_responses=len(responses),
        teams=team_results,
    )


# ---------------------------------------------------------------------------
# Stay & Exit Interviews (AES-256-GCM Encrypted Notes + Aggregated Themes)
# ---------------------------------------------------------------------------

@router.post("/interviews", response_model=StayExitInterviewOut, status_code=status.HTTP_201_CREATED)
def create_stay_exit_interview(
    payload: StayExitInterviewCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> StayExitInterviewOut:
    person = db.get(Person, payload.person_id)
    if person is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Person not found."})

    iv = StayExitInterview(
        person_id=payload.person_id,
        interview_type=payload.interview_type,
        interviewer_person_id=current_user.person_id,
        conducted_at=payload.conducted_at,
        primary_drivers=[d.strip() for d in payload.primary_drivers if d.strip()],
        structured_notes_enc=payload.structured_notes.strip(),
        themes=[t.strip() for t in payload.themes if t.strip()],
        attrition_reason_category=payload.attrition_reason_category,
    )
    db.add(iv)
    db.flush()
    record_audit(
        db,
        action="CREATE",
        resource_type="stay_exit_interview",
        resource_id=iv.id,
        actor=current_user,
        target_person_id=iv.person_id,
        diff={"interview_type": iv.interview_type, "structured_notes_enc": "[ENCRYPTED_REDACTED]"},
        request=request,
    )
    db.commit()
    loaded = db.scalar(
        select(StayExitInterview)
        .options(selectinload(StayExitInterview.person), selectinload(StayExitInterview.interviewer))
        .where(StayExitInterview.id == iv.id)
    )
    assert loaded is not None
    return StayExitInterviewOut(
        id=loaded.id,
        person_id=loaded.person_id,
        person_name=loaded.person.full_name if loaded.person else "",
        interview_type=loaded.interview_type,
        interviewer_person_id=loaded.interviewer_person_id,
        interviewer_name=loaded.interviewer.full_name if loaded.interviewer else "",
        conducted_at=loaded.conducted_at,
        primary_drivers=loaded.primary_drivers or [],
        structured_notes=loaded.structured_notes_enc,
        themes=loaded.themes or [],
        attrition_reason_category=loaded.attrition_reason_category,
        created_at=loaded.created_at,
    )


@router.get("/interviews", response_model=list[StayExitInterviewOut])
def list_stay_exit_interviews(
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> list[StayExitInterviewOut]:
    rows = db.scalars(
        select(StayExitInterview)
        .options(selectinload(StayExitInterview.person), selectinload(StayExitInterview.interviewer))
        .order_by(StayExitInterview.conducted_at.desc())
    ).all()
    record_audit(
        db,
        action="READ",
        resource_type="stay_exit_interviews",
        resource_id="list",
        actor=current_user,
        diff={"count": len(rows)},
        request=request,
    )
    db.commit()
    return [
        StayExitInterviewOut(
            id=r.id,
            person_id=r.person_id,
            person_name=r.person.full_name if r.person else "",
            interview_type=r.interview_type,
            interviewer_person_id=r.interviewer_person_id,
            interviewer_name=r.interviewer.full_name if r.interviewer else "",
            conducted_at=r.conducted_at,
            primary_drivers=r.primary_drivers or [],
            structured_notes=r.structured_notes_enc,
            themes=r.themes or [],
            attrition_reason_category=r.attrition_reason_category,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/interviews/themes", response_model=InterviewThemesOut)
def get_interview_themes(
    _current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> InterviewThemesOut:
    min_size = max(get_settings().min_anonymity_group_size, 5)
    rows = db.scalars(select(StayExitInterview)).all()
    if not is_group_privacy_eligible(len(rows), min_size):
        return InterviewThemesOut(
            suppressed=True,
            suppression_reason=f"Minimum of {min_size} stay/exit interviews required before displaying aggregated themes.",
            interview_count=len(rows),
            top_themes=[],
        )
    counter: Counter[str] = Counter()
    for r in rows:
        for theme in r.themes or []:
            counter[theme.strip().lower()] += 1
    return InterviewThemesOut(
        suppressed=False,
        interview_count=len(rows),
        top_themes=[{"theme": k, "count": v} for k, v in counter.most_common(10)],
    )


# ---------------------------------------------------------------------------
# Team Attrition-Risk Dashboard (k-anonymity >= 5 + Zero Protected Attributes)
# ---------------------------------------------------------------------------

@router.post("/attrition/recompute")
def recompute_attrition(
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR)),
    db: Session = Depends(get_db),
) -> dict:
    snaps = recompute_team_attrition_snapshots(db, actor=current_user)
    db.commit()
    return {
        "teams_computed": len(snaps),
        "eligible_teams": sum(1 for s in snaps if s.eligible_for_display),
        "suppressed_teams": sum(1 for s in snaps if not s.eligible_for_display),
    }


@router.get("/attrition/dashboard", response_model=AttritionDashboardOut)
def get_attrition_dashboard(
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> AttritionDashboardOut:
    min_size = max(get_settings().min_anonymity_group_size, 5)

    # Ensure latest snapshots exist
    latest_date = db.scalar(select(func.max(TeamAttritionSnapshot.snapshot_date)))
    if latest_date is None:
        recompute_team_attrition_snapshots(db, actor=current_user)
        db.commit()
        latest_date = db.scalar(select(func.max(TeamAttritionSnapshot.snapshot_date)))

    stmt = (
        select(TeamAttritionSnapshot)
        .options(selectinload(TeamAttritionSnapshot.team).selectinload(Team.department))
        .where(TeamAttritionSnapshot.snapshot_date == latest_date)
    )

    # Least-privilege Manager scoping: managers see ONLY their own team
    if current_user.system_role == SystemRole.MANAGER.value:
        caller_person = db.get(Person, current_user.person_id)
        mgr_teams = db.scalars(select(Team.id).where(Team.manager_person_id == current_user.person_id)).all()
        allowed_team_ids = set(mgr_teams)
        if caller_person and caller_person.team_id:
            allowed_team_ids.add(caller_person.team_id)
        stmt = stmt.where(TeamAttritionSnapshot.team_id.in_(allowed_team_ids))

    snaps = db.scalars(stmt).all()
    snaps.sort(key=lambda s: (not s.eligible_for_display, -(s.risk_score or 0.0), s.team.name if s.team else ""))

    cards: list[TeamAttritionCardOut] = []
    for s in snaps:
        if not s.eligible_for_display or not is_group_privacy_eligible(s.headcount, min_size):
            cards.append(
                TeamAttritionCardOut(
                    team_id=s.team_id,
                    team_name=s.team.name if s.team else "",
                    department_name=s.team.department.name if s.team and s.team.department else None,
                    headcount=s.headcount,
                    suppressed=True,
                    suppression_reason=f"Minimum group size of {min_size} required to protect individual privacy.",
                    risk_score=None,
                    risk_band="suppressed_privacy",
                    contributing_factors=[],
                    ai_narrative_insight=None,
                    protected_attributes_used=False,
                    snapshot_date=s.snapshot_date,
                )
            )
        else:
            cards.append(
                TeamAttritionCardOut(
                    team_id=s.team_id,
                    team_name=s.team.name if s.team else "",
                    department_name=s.team.department.name if s.team and s.team.department else None,
                    headcount=s.headcount,
                    suppressed=False,
                    risk_score=s.risk_score,
                    risk_band=s.risk_band,
                    contributing_factors=list(s.contributing_factors or []),
                    ai_narrative_insight=s.ai_narrative_insight,
                    protected_attributes_used=False,
                    snapshot_date=s.snapshot_date,
                )
            )

    record_audit(
        db,
        action="READ",
        resource_type="attrition_dashboard",
        resource_id=str(latest_date),
        actor=current_user,
        diff={"teams_shown": len(cards), "suppressed_count": sum(1 for c in cards if c.suppressed)},
        request=request,
    )
    db.commit()

    return AttritionDashboardOut(
        min_group_size=min_size,
        protected_attributes_used=False,
        eligible_teams_count=sum(1 for c in cards if not c.suppressed),
        suppressed_teams_count=sum(1 for c in cards if c.suppressed),
        teams=cards,
    )
