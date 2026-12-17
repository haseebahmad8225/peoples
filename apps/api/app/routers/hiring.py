"""Phase 5 Hiring & ATS router: Job Postings, Kanban Pipeline, Anonymized AI Matching, Interview Scheduling & Blind Scorecards."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.audit import record_audit
from app.core.database import get_db
from app.core.rbac import get_current_user, require_roles
from app.models.core import Document, Person, PersonSkill, SystemRole, User
from app.models.hiring import Application, InterviewSchedule, InterviewScorecard, JobPosting
from app.schemas.hiring import (
    ApplicationOut,
    ApplyRequest,
    InterviewCreate,
    InterviewOut,
    InterviewUpdate,
    JobPostingCreate,
    JobPostingOut,
    JobPostingUpdate,
    KanbanPipelineResponse,
    ScorecardCreate,
    ScorecardOut,
    ScorecardsListResponse,
    StageTransitionRequest,
)
from app.services.core.storage import save_blob
from app.services.hiring.matcher import match_application_resume

router = APIRouter(prefix="/hiring", tags=["Hiring & ATS"])

KANBAN_STAGES = ("applied", "screening", "interview", "offer", "hired", "rejected")
DECISION_GATED_STAGES = {"offer", "hired", "rejected"}


def _is_hr_admin(user: User) -> bool:
    return user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value)


def _is_assigned_interviewer_for_app(app_obj: Application, person_id: uuid.UUID) -> bool:
    pid = str(person_id)
    return any(pid in (iv.interviewer_person_ids or []) for iv in (app_obj.interviews or []))


def _can_manage_job(user: User, job: JobPosting) -> bool:
    return _is_hr_admin(user) or user.person_id == job.hiring_manager_id


def _can_view_pipeline(user: User, job: JobPosting) -> bool:
    if _can_manage_job(user, job):
        return True
    pid = str(user.person_id)
    for app_obj in job.applications or []:
        if any(pid in (iv.interviewer_person_ids or []) for iv in (app_obj.interviews or [])):
            return True
    return False


def _serialize_job(job: JobPosting, apps_count: int = 0, can_view: bool = True) -> JobPostingOut:
    return JobPostingOut(
        id=job.id,
        role_id=job.role_id,
        role_title=job.role.title if job.role else "",
        department_id=job.department_id,
        department_name=job.department.name if job.department else "",
        hiring_manager_id=job.hiring_manager_id,
        hiring_manager_name=job.hiring_manager.full_name if job.hiring_manager else "",
        title=job.title,
        description=job.description,
        required_skills=list(job.required_skills or []),
        location=job.location,
        employment_type=job.employment_type,
        salary_band_min=job.salary_band_min,
        salary_band_max=job.salary_band_max,
        status=job.status,
        applications_count=apps_count,
        can_view_pipeline=can_view,
        published_at=job.published_at,
        created_at=job.created_at,
    )


def _serialize_application(app_obj: Application) -> ApplicationOut:
    return ApplicationOut(
        id=app_obj.id,
        job_posting_id=app_obj.job_posting_id,
        job_title=app_obj.job_posting.title if app_obj.job_posting else "",
        candidate_person_id=app_obj.candidate_person_id,
        candidate_name=app_obj.candidate.full_name if app_obj.candidate else "",
        candidate_stage=app_obj.candidate.lifecycle_stage if app_obj.candidate else "candidate",
        resume_document_id=app_obj.resume_document_id,
        stage=app_obj.stage,
        stage_order=app_obj.stage_order,
        anonymized_resume_text=app_obj.anonymized_resume_text,
        anonymization_report=app_obj.anonymization_report,
        ai_match_score=app_obj.ai_match_score,
        ai_match_explanation=app_obj.ai_match_explanation,
        ai_match_rubric=app_obj.ai_match_rubric,
        decision_reason=app_obj.decision_reason,
        decision_at=app_obj.decision_at,
        interviews_count=len(app_obj.interviews or []),
        scorecards_count=len(app_obj.scorecards or []),
        created_at=app_obj.created_at,
        updated_at=app_obj.updated_at,
    )


def _load_application(db: Session, app_id: uuid.UUID) -> Application:
    app_obj = db.scalar(
        select(Application)
        .options(
            selectinload(Application.job_posting).selectinload(JobPosting.role),
            selectinload(Application.job_posting).selectinload(JobPosting.department),
            selectinload(Application.job_posting).selectinload(JobPosting.hiring_manager),
            selectinload(Application.candidate).selectinload(Person.skills).selectinload(PersonSkill.skill),
            selectinload(Application.resume_document),
            selectinload(Application.interviews),
            selectinload(Application.scorecards).selectinload(InterviewScorecard.interviewer),
        )
        .where(Application.id == app_id)
    )
    if app_obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Application not found."})
    return app_obj


# ---------------------------------------------------------------------------
# Job Postings
# ---------------------------------------------------------------------------

@router.get("/jobs", response_model=list[JobPostingOut])
def list_jobs(
    job_status: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[JobPostingOut]:
    stmt = select(JobPosting).options(
        selectinload(JobPosting.role),
        selectinload(JobPosting.department),
        selectinload(JobPosting.hiring_manager),
        selectinload(JobPosting.applications).selectinload(Application.interviews),
    )
    if current_user.system_role == SystemRole.CANDIDATE.value:
        stmt = stmt.where(JobPosting.status == "open")
    elif job_status:
        stmt = stmt.where(JobPosting.status == job_status)

    jobs = db.scalars(stmt.order_by(JobPosting.created_at.desc())).all()
    return [_serialize_job(j, len(j.applications or []), _can_view_pipeline(current_user, j)) for j in jobs]


@router.post("/jobs", response_model=JobPostingOut, status_code=status.HTTP_201_CREATED)
def create_job(
    payload: JobPostingCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> JobPostingOut:
    hm_id = payload.hiring_manager_id or current_user.person_id
    now = datetime.now(timezone.utc)
    job = JobPosting(
        role_id=payload.role_id,
        department_id=payload.department_id,
        hiring_manager_id=hm_id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        required_skills=[s.strip() for s in payload.required_skills if s.strip()],
        location=payload.location.strip(),
        employment_type=payload.employment_type,
        salary_band_min=payload.salary_band_min,
        salary_band_max=payload.salary_band_max,
        status=payload.status,
        published_at=now if payload.status == "open" else None,
    )
    db.add(job)
    db.flush()
    record_audit(
        db,
        action="CREATE",
        resource_type="job_posting",
        resource_id=job.id,
        actor=current_user,
        diff={"title": job.title, "status": job.status, "required_skills": job.required_skills},
        request=request,
    )
    db.commit()
    loaded = db.scalar(
        select(JobPosting)
        .options(selectinload(JobPosting.role), selectinload(JobPosting.department), selectinload(JobPosting.hiring_manager))
        .where(JobPosting.id == job.id)
    )
    assert loaded is not None
    return _serialize_job(loaded, 0)


@router.patch("/jobs/{job_id}", response_model=JobPostingOut)
def update_job(
    job_id: uuid.UUID,
    payload: JobPostingUpdate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> JobPostingOut:
    job = db.scalar(
        select(JobPosting)
        .options(selectinload(JobPosting.role), selectinload(JobPosting.department), selectinload(JobPosting.hiring_manager))
        .where(JobPosting.id == job_id)
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Job posting not found."})
    if not _can_manage_job(current_user, job):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Only HR, Admin, or the Hiring Manager may edit this job."})

    for field in ("title", "description", "required_skills", "location", "status"):
        val = getattr(payload, field)
        if val is not None:
            setattr(job, field, val)
    if payload.status == "open" and job.published_at is None:
        job.published_at = datetime.now(timezone.utc)

    record_audit(
        db,
        action="UPDATE",
        resource_type="job_posting",
        resource_id=job.id,
        actor=current_user,
        diff={"status": job.status, "title": job.title},
        request=request,
    )
    db.commit()
    apps_cnt = db.scalar(select(func.count(Application.id)).where(Application.job_posting_id == job.id)) or 0
    return _serialize_job(job, apps_cnt)


# ---------------------------------------------------------------------------
# Applications, Kanban ATS Pipeline & Anonymized Resume Matching
# ---------------------------------------------------------------------------

@router.post("/jobs/{job_id}/apply", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
def apply_to_job(
    job_id: uuid.UUID,
    payload: ApplyRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationOut:
    job = db.get(JobPosting, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Job posting not found."})
    if job.status != "open" and not _is_hr_admin(current_user):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": "JOB_CLOSED", "message": "This job posting is not accepting applications."})

    candidate_id = payload.candidate_person_id if (_is_hr_admin(current_user) and payload.candidate_person_id) else current_user.person_id
    existing = db.scalar(
        select(Application).where(Application.job_posting_id == job_id, Application.candidate_person_id == candidate_id)
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"code": "ALREADY_APPLIED", "message": "Candidate has already applied for this posting."})

    resume_doc_id = payload.resume_document_id
    if payload.resume_text and not resume_doc_id:
        raw_bytes = payload.resume_text.encode("utf-8")
        skey, checksum, size_bytes = save_blob(raw_bytes, encrypt=True)
        cand = db.get(Person, candidate_id)
        doc = Document(
            owner_person_id=candidate_id,
            category="resume",
            title=f"Resume_{(cand.first_name if cand else 'Candidate')}_{job.id.hex[:6]}.txt",
            storage_key=skey,
            mime_type="text/plain",
            size_bytes=size_bytes,
            sha256_checksum=checksum,
            is_encrypted=True,
            extracted_text=payload.resume_text,
            uploaded_by_user_id=current_user.id,
        )
        db.add(doc)
        db.flush()
        resume_doc_id = doc.id

    app_obj = Application(
        job_posting_id=job_id,
        candidate_person_id=candidate_id,
        resume_document_id=resume_doc_id,
        stage="applied",
        stage_order=0,
    )
    db.add(app_obj)
    db.flush()

    loaded = _load_application(db, app_obj.id)
    # Run anonymized resume-to-role matching automatically upon application
    match_application_resume(db, application=loaded, raw_resume_text=payload.resume_text, actor=current_user)

    record_audit(
        db,
        action="CREATE",
        resource_type="application",
        resource_id=loaded.id,
        actor=current_user,
        target_person_id=candidate_id,
        diff={"job_posting_id": str(job_id), "stage": "applied", "ai_match_score": loaded.ai_match_score},
        request=request,
    )
    db.commit()
    return _serialize_application(loaded)


@router.get("/my-applications", response_model=list[ApplicationOut])
def my_applications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ApplicationOut]:
    apps = db.scalars(
        select(Application)
        .options(
            selectinload(Application.job_posting),
            selectinload(Application.candidate),
            selectinload(Application.interviews),
            selectinload(Application.scorecards),
        )
        .where(Application.candidate_person_id == current_user.person_id)
        .order_by(Application.created_at.desc())
    ).all()
    return [_serialize_application(a) for a in apps]


@router.get("/jobs/{job_id}/pipeline", response_model=KanbanPipelineResponse)
def get_job_pipeline(
    job_id: uuid.UUID,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER, SystemRole.EMPLOYEE)),
    db: Session = Depends(get_db),
) -> KanbanPipelineResponse:
    job = db.scalar(
        select(JobPosting)
        .options(
            selectinload(JobPosting.role),
            selectinload(JobPosting.department),
            selectinload(JobPosting.hiring_manager),
            selectinload(JobPosting.applications).selectinload(Application.candidate),
            selectinload(JobPosting.applications).selectinload(Application.interviews),
            selectinload(JobPosting.applications).selectinload(Application.scorecards),
        )
        .where(JobPosting.id == job_id)
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Job posting not found."})
    if not _can_view_pipeline(current_user, job):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN_SCOPE", "message": "Only HR, Admin, the Hiring Manager, or assigned interviewers may view this pipeline."},
        )

    columns: dict[str, list[ApplicationOut]] = {s: [] for s in KANBAN_STAGES}
    for app_obj in sorted(job.applications, key=lambda a: (a.stage_order, a.created_at)):
        # Assigned interviewers (non-HM/HR/Admin) see only applications they are scheduled to interview
        if not _can_manage_job(current_user, job) and not _is_assigned_interviewer_for_app(app_obj, current_user.person_id):
            continue
        col_key = app_obj.stage if app_obj.stage in columns else "applied"
        columns[col_key].append(_serialize_application(app_obj))

    return KanbanPipelineResponse(job=_serialize_job(job, len(job.applications)), columns=columns)


@router.post("/applications/{app_id}/match", response_model=ApplicationOut)
def rerun_resume_match(
    app_id: uuid.UUID,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> ApplicationOut:
    app_obj = _load_application(db, app_id)
    if not _can_manage_job(current_user, app_obj.job_posting):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})

    match_application_resume(db, application=app_obj, actor=current_user)
    db.commit()
    return _serialize_application(app_obj)


@router.patch("/applications/{app_id}/stage", response_model=ApplicationOut)
def move_application_stage(
    app_id: uuid.UUID,
    payload: StageTransitionRequest,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> ApplicationOut:
    """Move application across Kanban stages; offer/hired/rejected require human decision_reason."""
    app_obj = _load_application(db, app_id)
    if not _can_manage_job(current_user, app_obj.job_posting):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Only HR, Admin, or the Hiring Manager may move pipeline stages."})

    if payload.stage in DECISION_GATED_STAGES and (not payload.decision_reason or len(payload.decision_reason.strip()) < 5):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "DECISION_REASON_REQUIRED",
                "message": f"Human hiring decision reason (min 5 characters) is required when moving a candidate to '{payload.stage}'.",
            },
        )

    prev_stage = app_obj.stage
    app_obj.stage = payload.stage
    app_obj.stage_order = payload.stage_order

    if payload.stage in DECISION_GATED_STAGES:
        app_obj.decision_by_user_id = current_user.id
        app_obj.decision_reason = payload.decision_reason.strip() if payload.decision_reason else None
        app_obj.decision_at = datetime.now(timezone.utc)

    record_audit(
        db,
        action="DECISION" if payload.stage in DECISION_GATED_STAGES else "UPDATE",
        resource_type="application_stage",
        resource_id=app_obj.id,
        actor=current_user,
        target_person_id=app_obj.candidate_person_id,
        diff={
            "from_stage": prev_stage,
            "to_stage": payload.stage,
            "decision_reason": app_obj.decision_reason,
            "human_decision": payload.stage in DECISION_GATED_STAGES,
        },
        request=request,
    )
    db.commit()
    return _serialize_application(app_obj)


# ---------------------------------------------------------------------------
# Interview Scheduling & Blind Structured Scorecards
# ---------------------------------------------------------------------------

def _serialize_interview(db: Session, iv: InterviewSchedule) -> InterviewOut:
    ids = [uuid.UUID(s) for s in (iv.interviewer_person_ids or [])]
    people = db.scalars(select(Person).where(Person.id.in_(ids))).all() if ids else []
    name_map = {str(p.id): p.full_name for p in people}
    return InterviewOut(
        id=iv.id,
        application_id=iv.application_id,
        stage_name=iv.stage_name,
        scheduled_start=iv.scheduled_start,
        scheduled_end=iv.scheduled_end,
        location_or_link=iv.location_or_link,
        interviewer_person_ids=list(iv.interviewer_person_ids or []),
        interviewer_names=[name_map.get(s, s[:8]) for s in (iv.interviewer_person_ids or [])],
        status=iv.status,
        scorecards_submitted=len(iv.scorecards or []),
    )


@router.get("/applications/{app_id}/interviews", response_model=list[InterviewOut])
def list_interviews(
    app_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[InterviewOut]:
    app_obj = _load_application(db, app_id)
    allowed = (
        _can_manage_job(current_user, app_obj.job_posting)
        or current_user.person_id == app_obj.candidate_person_id
        or _is_assigned_interviewer_for_app(app_obj, current_user.person_id)
    )
    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})

    ivs = db.scalars(
        select(InterviewSchedule)
        .options(selectinload(InterviewSchedule.scorecards))
        .where(InterviewSchedule.application_id == app_id)
        .order_by(InterviewSchedule.scheduled_start.asc())
    ).all()
    return [_serialize_interview(db, iv) for iv in ivs]


@router.post("/applications/{app_id}/interviews", response_model=InterviewOut, status_code=status.HTTP_201_CREATED)
def schedule_interview(
    app_id: uuid.UUID,
    payload: InterviewCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> InterviewOut:
    app_obj = _load_application(db, app_id)
    if not _can_manage_job(current_user, app_obj.job_posting):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})
    if payload.scheduled_end <= payload.scheduled_start:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": "INVALID_TIME_WINDOW", "message": "Interview end time must be after start time."})

    iv = InterviewSchedule(
        application_id=app_id,
        stage_name=payload.stage_name.strip(),
        scheduled_start=payload.scheduled_start,
        scheduled_end=payload.scheduled_end,
        location_or_link=payload.location_or_link.strip(),
        interviewer_person_ids=[str(pid) for pid in payload.interviewer_person_ids],
        status="scheduled",
    )
    db.add(iv)
    if app_obj.stage in ("applied", "screening"):
        app_obj.stage = "interview"
    db.flush()

    record_audit(
        db,
        action="CREATE",
        resource_type="interview_schedule",
        resource_id=iv.id,
        actor=current_user,
        target_person_id=app_obj.candidate_person_id,
        diff={"stage_name": iv.stage_name, "interviewers_count": len(iv.interviewer_person_ids)},
        request=request,
    )
    db.commit()
    loaded = db.scalar(select(InterviewSchedule).options(selectinload(InterviewSchedule.scorecards)).where(InterviewSchedule.id == iv.id))
    assert loaded is not None
    return _serialize_interview(db, loaded)


@router.patch("/interviews/{interview_id}", response_model=InterviewOut)
def update_interview(
    interview_id: uuid.UUID,
    payload: InterviewUpdate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER)),
    db: Session = Depends(get_db),
) -> InterviewOut:
    iv = db.scalar(
        select(InterviewSchedule)
        .options(selectinload(InterviewSchedule.application).selectinload(Application.job_posting), selectinload(InterviewSchedule.scorecards))
        .where(InterviewSchedule.id == interview_id)
    )
    if iv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Interview not found."})
    if not _can_manage_job(current_user, iv.application.job_posting):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})

    for field in ("scheduled_start", "scheduled_end", "location_or_link", "status"):
        val = getattr(payload, field)
        if val is not None:
            setattr(iv, field, val)

    record_audit(
        db,
        action="UPDATE",
        resource_type="interview_schedule",
        resource_id=iv.id,
        actor=current_user,
        target_person_id=iv.application.candidate_person_id,
        diff={"status": iv.status},
        request=request,
    )
    db.commit()
    return _serialize_interview(db, iv)


@router.post("/interviews/{interview_id}/scorecards", response_model=ScorecardOut, status_code=status.HTTP_201_CREATED)
def submit_scorecard(
    interview_id: uuid.UUID,
    payload: ScorecardCreate,
    request: Request,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER, SystemRole.EMPLOYEE)),
    db: Session = Depends(get_db),
) -> ScorecardOut:
    iv = db.scalar(
        select(InterviewSchedule)
        .options(selectinload(InterviewSchedule.application).selectinload(Application.job_posting))
        .where(InterviewSchedule.id == interview_id)
    )
    if iv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Interview not found."})

    is_assigned = str(current_user.person_id) in (iv.interviewer_person_ids or [])
    if not (is_assigned or _can_manage_job(current_user, iv.application.job_posting)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCORECARD", "message": "Only assigned interviewers, HR, Admin, or Hiring Manager may submit scorecards."})

    existing = db.scalar(
        select(InterviewScorecard).where(
            InterviewScorecard.interview_schedule_id == interview_id,
            InterviewScorecard.interviewer_person_id == current_user.person_id,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"code": "SCORECARD_EXISTS", "message": "You have already submitted a scorecard for this interview."})

    sc = InterviewScorecard(
        interview_schedule_id=interview_id,
        application_id=iv.application_id,
        interviewer_person_id=current_user.person_id,
        rubric_scores=[r.model_dump() for r in payload.rubric_scores],
        overall_rating=payload.overall_rating,
        recommendation=payload.recommendation,
        strengths=payload.strengths.strip(),
        concerns=payload.concerns.strip() if payload.concerns else None,
    )
    db.add(sc)
    db.flush()

    record_audit(
        db,
        action="CREATE",
        resource_type="interview_scorecard",
        resource_id=sc.id,
        actor=current_user,
        target_person_id=iv.application.candidate_person_id,
        diff={"overall_rating": sc.overall_rating, "recommendation": sc.recommendation},
        request=request,
    )
    db.commit()
    loaded = db.scalar(
        select(InterviewScorecard).options(selectinload(InterviewScorecard.interviewer)).where(InterviewScorecard.id == sc.id)
    )
    assert loaded is not None
    return ScorecardOut(
        id=loaded.id,
        interview_schedule_id=loaded.interview_schedule_id,
        application_id=loaded.application_id,
        interviewer_person_id=loaded.interviewer_person_id,
        interviewer_name=loaded.interviewer.full_name if loaded.interviewer else "",
        rubric_scores=loaded.rubric_scores or [],
        overall_rating=loaded.overall_rating,
        recommendation=loaded.recommendation,
        strengths=loaded.strengths,
        concerns=loaded.concerns,
        submitted_at=loaded.submitted_at,
    )


@router.get("/applications/{app_id}/scorecards", response_model=ScorecardsListResponse)
def list_application_scorecards(
    app_id: uuid.UUID,
    current_user: User = Depends(require_roles(SystemRole.ADMIN, SystemRole.HR, SystemRole.MANAGER, SystemRole.EMPLOYEE)),
    db: Session = Depends(get_db),
) -> ScorecardsListResponse:
    """List structured scorecards with blind-review mode for interviewers who have not yet submitted."""
    app_obj = _load_application(db, app_id)
    can_manage = _can_manage_job(current_user, app_obj.job_posting)
    is_interviewer = _is_assigned_interviewer_for_app(app_obj, current_user.person_id)

    if not (can_manage or is_interviewer):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": "Access denied."})

    all_cards = db.scalars(
        select(InterviewScorecard)
        .options(selectinload(InterviewScorecard.interviewer))
        .where(InterviewScorecard.application_id == app_id)
        .order_by(InterviewScorecard.submitted_at.desc())
    ).all()
    caller_submitted = any(c.interviewer_person_id == current_user.person_id for c in all_cards)

    # Blind-review mode: non-HR/Admin/HM interviewers cannot view peers' scorecards until submitting their own
    if not can_manage and not caller_submitted:
        return ScorecardsListResponse(
            blind_mode_locked=True,
            blind_mode_message="Blind review active: submit your own structured scorecard first to view peer evaluations.",
            items=[],
        )

    return ScorecardsListResponse(
        blind_mode_locked=False,
        items=[
            ScorecardOut(
                id=c.id,
                interview_schedule_id=c.interview_schedule_id,
                application_id=c.application_id,
                interviewer_person_id=c.interviewer_person_id,
                interviewer_name=c.interviewer.full_name if c.interviewer else "",
                rubric_scores=c.rubric_scores or [],
                overall_rating=c.overall_rating,
                recommendation=c.recommendation,
                strengths=c.strengths,
                concerns=c.concerns,
                submitted_at=c.submitted_at,
            )
            for c in all_cards
        ],
    )
