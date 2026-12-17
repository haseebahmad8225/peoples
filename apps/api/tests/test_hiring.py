"""Phase 5 test suite: Resume anonymizer, anonymized AI role matching, Kanban human decision gates, interview scheduling, and blind scorecards."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.core import AuditLog
from app.seed import DEMO_PASSWORD
from app.services.hiring.anonymizer import anonymize_resume


def login_as(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> dict:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_resume_anonymizer_strips_pii_years_and_pronouns():
    raw = (
        "Ms. Nadia Kowalski | nadia.kowalski@personal.org | +1-415-555-0244\n"
        "742 Mission St, San Francisco, CA | https://github.com/nadiakowalski\n"
        "Born: 1991 | Class of 2013 | Age: 34\n"
        "She designed Python, FastAPI, and PostgreSQL platforms with strong System Design skills."
    )
    anon, report = anonymize_resume(raw, first_name="Nadia", last_name="Kowalski")

    for forbidden in ("Nadia", "Kowalski", "nadia.kowalski@personal.org", "415-555-0244", "github.com", "742 Mission", "1991", "2013", "Ms.", "She"):
        assert forbidden.lower() not in anon.lower(), f"Expected '{forbidden}' to be redacted from: {anon}"

    # Technical skills MUST be preserved for fair skill matching
    for skill in ("Python", "FastAPI", "PostgreSQL", "System Design"):
        assert skill in anon

    assert report["pii_stripped_before_llm"] is True
    assert report["total_redactions"] >= 8


def test_candidate_apply_anonymized_match_and_human_decision_stage_gate(client: TestClient, db_session: Session):
    cand = login_as(client, "candidate@peopleos.io")
    mgr = login_as(client, "manager@peopleos.io")

    # Candidate sees open jobs and applies with a resume containing PII/age/pronouns
    jobs = client.get("/api/v1/hiring/jobs", headers=auth_headers(cand["access_token"])).json()
    eng_job = next(j for j in jobs if "Senior Platform Engineer" in j["title"])

    applied = client.post(
        f"/api/v1/hiring/jobs/{eng_job['id']}/apply",
        headers=auth_headers(cand["access_token"]),
        json={
            "resume_text": (
                "Mr. Jordan Rivera | candidate@peopleos.io | 415-555-0180 | Born: 1994\n"
                "He built Python, FastAPI, PostgreSQL, React, and System Design infrastructure."
            )
        },
    )
    assert applied.status_code == 201
    app_data = applied.json()
    assert app_data["stage"] == "applied"
    assert app_data["ai_match_score"] == 100.0
    assert "Jordan" not in app_data["anonymized_resume_text"]
    assert "candidate@peopleos.io" not in app_data["anonymized_resume_text"]
    assert "1994" not in app_data["anonymized_resume_text"]
    assert app_data["ai_match_rubric"]["protected_attributes_used"] is False
    assert app_data["ai_match_rubric"]["requires_human_decision"] is True

    # Moving to 'screening' works without decision_reason
    screen = client.patch(
        f"/api/v1/hiring/applications/{app_data['id']}/stage",
        headers=auth_headers(mgr["access_token"]),
        json={"stage": "screening"},
    )
    assert screen.status_code == 200
    assert screen.json()["stage"] == "screening"

    # Moving to 'offer' or 'rejected' WITHOUT human decision_reason MUST fail with 422
    no_reason = client.patch(
        f"/api/v1/hiring/applications/{app_data['id']}/stage",
        headers=auth_headers(mgr["access_token"]),
        json={"stage": "offer"},
    )
    assert no_reason.status_code == 422
    assert no_reason.json()["error"]["code"] == "DECISION_REASON_REQUIRED"

    # Moving to 'offer' WITH documented human decision_reason succeeds and writes DECISION audit log
    with_reason = client.patch(
        f"/api/v1/hiring/applications/{app_data['id']}/stage",
        headers=auth_headers(mgr["access_token"]),
        json={"stage": "offer", "decision_reason": "Unanimous strong interview performance across system design and Python depth."},
    )
    assert with_reason.status_code == 200
    assert with_reason.json()["stage"] == "offer"

    dec_logs = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "DECISION", AuditLog.resource_type == "application_stage", AuditLog.resource_id == app_data["id"])
    ).all()
    assert len(dec_logs) == 1
    assert dec_logs[0].diff_redacted["human_decision"] is True


def test_interview_scheduling_and_blind_scorecard_isolation(client: TestClient):
    mgr = login_as(client, "manager@peopleos.io")
    emp = login_as(client, "employee@peopleos.io")  # Priya Nair — assigned interviewer for Nadia Kowalski

    jobs = client.get("/api/v1/hiring/jobs", headers=auth_headers(mgr["access_token"])).json()
    eng_job = next(j for j in jobs if "Senior Platform Engineer" in j["title"])

    # 1. Manager sees full pipeline including Nadia Kowalski and Marcus's submitted scorecard
    pipeline = client.get(f"/api/v1/hiring/jobs/{eng_job['id']}/pipeline", headers=auth_headers(mgr["access_token"])).json()
    nadia_app = next(a for a in pipeline["columns"]["interview"] if a["candidate_name"] == "Nadia Kowalski")

    mgr_cards = client.get(
        f"/api/v1/hiring/applications/{nadia_app['id']}/scorecards",
        headers=auth_headers(mgr["access_token"]),
    ).json()
    assert mgr_cards["blind_mode_locked"] is False
    assert len(mgr_cards["items"]) == 1

    # 2. Assigned interviewer (Priya Nair) BEFORE submitting her scorecard -> BLIND MODE LOCKED!
    priya_before = client.get(
        f"/api/v1/hiring/applications/{nadia_app['id']}/scorecards",
        headers=auth_headers(emp["access_token"]),
    ).json()
    assert priya_before["blind_mode_locked"] is True
    assert priya_before["items"] == []

    # 3. Priya submits her own structured scorecard -> Blind Mode unlocks and shows both scorecards
    ivs = client.get(
        f"/api/v1/hiring/applications/{nadia_app['id']}/interviews",
        headers=auth_headers(emp["access_token"]),
    ).json()
    assert len(ivs) >= 1

    submitted = client.post(
        f"/api/v1/hiring/interviews/{ivs[0]['id']}/scorecards",
        headers=auth_headers(emp["access_token"]),
        json={
            "rubric_scores": [
                {"criterion": "Technical Depth", "score": 5},
                {"criterion": "System Design", "score": 4},
                {"criterion": "Collaboration", "score": 5},
            ],
            "overall_rating": 5,
            "recommendation": "strong_yes",
            "strengths": "Deep PostgreSQL indexing and security architecture expertise.",
            "concerns": "None significant.",
        },
    )
    assert submitted.status_code == 201

    priya_after = client.get(
        f"/api/v1/hiring/applications/{nadia_app['id']}/scorecards",
        headers=auth_headers(emp["access_token"]),
    ).json()
    assert priya_after["blind_mode_locked"] is False
    assert len(priya_after["items"]) == 2

    # 4. Manager schedules an additional interview cleanly
    carlos_app = next(a for a in pipeline["columns"]["applied"] if a["candidate_name"] == "Carlos Mendez")
    start = datetime.now(timezone.utc) + timedelta(days=3)
    scheduled = client.post(
        f"/api/v1/hiring/applications/{carlos_app['id']}/interviews",
        headers=auth_headers(mgr["access_token"]),
        json={
            "stage_name": "Backend Pair Coding",
            "scheduled_start": start.isoformat(),
            "scheduled_end": (start + timedelta(hours=1)).isoformat(),
            "interviewer_person_ids": [mgr["user"]["person_id"]],
        },
    )
    assert scheduled.status_code == 201
    assert scheduled.json()["stage_name"] == "Backend Pair Coding"
