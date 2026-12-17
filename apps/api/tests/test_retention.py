"""Phase 6 test suite: Anonymous Pulse Surveys, Encrypted Stay/Exit Interviews, Team Attrition Dashboard (k >= 5 + complement suppression), and Audit Chain Integrity."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.core.privacy import apply_complement_suppression
from app.models.core import AuditLog, Person
from app.models.retention import PulseResponse
from app.seed import DEMO_PASSWORD


def login_as(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> dict:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_anonymous_pulse_submission_hmac_dedup_and_privacy_suppression(client: TestClient, db_session: Session):
    # Confirm schema structurally omits person_id from pulse_responses
    cols = {col["name"] for col in inspect(db_session.bind).get_columns("pulse_responses")}
    assert "person_id" not in cols
    assert "respondent_hash" in cols

    emp = login_as(client, "employee@peopleos.io")
    hr = login_as(client, "hr@peopleos.io")

    # Employee sees seeded Q4 open pulse survey and has not yet responded
    surveys = client.get("/api/v1/retention/surveys", headers=auth_headers(emp["access_token"])).json()
    assert len(surveys) >= 1
    q4 = surveys[0]
    assert q4["caller_has_responded"] is False
    assert q4["min_group_size"] >= 5

    # Submit anonymous response
    resp = client.post(
        f"/api/v1/retention/surveys/{q4['id']}/respond",
        headers=auth_headers(emp["access_token"]),
        json={"answers": {"q1": 5, "q2": 4, "q3": 5, "q4": 4}},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "recorded_anonymously"
    assert body["stored_person_id"] is False

    # Verify HMAC hash format in DB (64-char SHA-256 hex digest)
    all_hashes = db_session.scalars(select(PulseResponse.respondent_hash)).all()
    assert all(len(h) == 64 and all(c in "0123456789abcdef" for c in h) for h in all_hashes)

    # Second submission from same employee MUST be rejected via HMAC dedup
    dup = client.post(
        f"/api/v1/retention/surveys/{q4['id']}/respond",
        headers=auth_headers(emp["access_token"]),
        json={"answers": {"q1": 1, "q2": 1, "q3": 1, "q4": 1}},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "ALREADY_RESPONDED"

    # HR views aggregated team results: teams >= 5 visible, teams < 5 suppressed
    results_res = client.get(
        f"/api/v1/retention/surveys/{q4['id']}/results",
        headers=auth_headers(hr["access_token"]),
    )
    assert results_res.status_code == 200, results_res.text
    results = results_res.json()
    by_name = {t["team_name"]: t for t in results["teams"]}

    # Core Platform (5 seeded + 1 Priya = 6) and Product Design (5 seeded) are eligible
    assert by_name["Core Platform"]["suppressed"] is False
    assert by_name["Core Platform"]["response_count"] == 6
    assert by_name["Core Platform"]["avg_sentiment"] is not None
    assert len(by_name["Core Platform"]["question_averages"]) == 4

    assert by_name["Product Design"]["suppressed"] is False
    assert by_name["Product Design"]["response_count"] == 5
    assert by_name["Product Design"]["avg_sentiment"] is not None

    # Legal & Compliance (2) and People Operations (0) MUST be privacy-suppressed
    for small_team in ("Legal & Compliance", "People Operations"):
        assert by_name[small_team]["suppressed"] is True
        assert by_name[small_team]["avg_sentiment"] is None
        assert by_name[small_team]["question_averages"] == {}


def test_complement_suppression_prevents_subtraction_attack():
    # Exactly ONE group below k=5 alongside multiple eligible groups -> secondary suppression of smallest eligible group
    suppressed = apply_complement_suppression(
        {"team_large": 12, "team_medium": 6, "team_small": 3},
        min_size=5,
    )
    assert suppressed == {"team_small", "team_medium"}

    # When two or more groups are below k=5, subtraction cannot isolate a single small group
    suppressed_two = apply_complement_suppression(
        {"team_large": 12, "team_medium": 6, "team_small_a": 3, "team_small_b": 2},
        min_size=5,
    )
    assert suppressed_two == {"team_small_a", "team_small_b"}


def test_stay_exit_interviews_encryption_rbac_and_theme_suppression(client: TestClient, db_session: Session):
    hr = login_as(client, "hr@peopleos.io")
    mgr = login_as(client, "manager@peopleos.io")
    emp = login_as(client, "employee@peopleos.io")

    # Employee and Manager MUST NOT access individual stay/exit interviews
    assert client.get("/api/v1/retention/interviews", headers=auth_headers(emp["access_token"])).status_code == 403
    assert client.get("/api/v1/retention/interviews", headers=auth_headers(mgr["access_token"])).status_code == 403

    # HR can list seeded interviews and verify raw DB ciphertext
    listed = client.get("/api/v1/retention/interviews", headers=auth_headers(hr["access_token"]))
    assert listed.status_code == 200
    assert len(listed.json()) >= 2

    raw_ciphertexts = db_session.execute(text("SELECT structured_notes_enc FROM stay_exit_interviews")).scalars().all()
    assert len(raw_ciphertexts) >= 2
    assert all(isinstance(ct, str) and ct.startswith("v1:") for ct in raw_ciphertexts)

    # HR logs a new stay interview
    priya = db_session.scalar(select(Person).where(Person.first_name == "Priya", Person.last_name == "Nair"))
    assert priya is not None
    secret_note = "Confidential stay interview: Priya values architecture ownership and mentorship opportunities."
    created = client.post(
        "/api/v1/retention/interviews",
        headers=auth_headers(hr["access_token"]),
        json={
            "person_id": str(priya.id),
            "interview_type": "stay",
            "conducted_at": date.today().isoformat(),
            "primary_drivers": ["architecture_ownership", "mentorship"],
            "structured_notes": secret_note,
            "themes": ["mentorship", "career_growth"],
        },
    )
    assert created.status_code == 201, created.text
    created_data = created.json()
    assert created_data["structured_notes"] == secret_note

    # Verify newly inserted row is encrypted at rest and never plaintext in DB
    stored_ct = db_session.execute(
        text("SELECT structured_notes_enc FROM stay_exit_interviews WHERE id = :id"),
        {"id": created_data["id"]},
    ).scalar_one()
    assert stored_ct.startswith("v1:")
    assert "architecture ownership" not in stored_ct

    # Aggregated themes MUST stay suppressed while total interviews < 5
    themes = client.get("/api/v1/retention/interviews/themes", headers=auth_headers(hr["access_token"])).json()
    assert themes["suppressed"] is True
    assert themes["interview_count"] < 5
    assert themes["top_themes"] == []


def test_attrition_dashboard_privacy_shield_manager_scoping_and_audit_chain(client: TestClient, db_session: Session):
    hr = login_as(client, "hr@peopleos.io")
    mgr = login_as(client, "manager@peopleos.io")
    emp = login_as(client, "employee@peopleos.io")
    admin = login_as(client, "admin@peopleos.io")

    # Employee cannot access Attrition Dashboard
    assert client.get("/api/v1/retention/attrition/dashboard", headers=auth_headers(emp["access_token"])).status_code == 403

    # HR recomputes and views full dashboard
    recomp = client.post("/api/v1/retention/attrition/recompute", headers=auth_headers(hr["access_token"]))
    assert recomp.status_code == 200
    assert recomp.json()["eligible_teams"] == 2
    assert recomp.json()["suppressed_teams"] == 2

    hr_dash = client.get("/api/v1/retention/attrition/dashboard", headers=auth_headers(hr["access_token"])).json()
    assert hr_dash["min_group_size"] >= 5
    assert hr_dash["protected_attributes_used"] is False
    assert hr_dash["eligible_teams_count"] == 2
    assert hr_dash["suppressed_teams_count"] == 2

    by_team = {t["team_name"]: t for t in hr_dash["teams"]}

    # Eligible teams (>= 5) show risk score, non-protected factors, and advisory AI coaching insight
    for eligible_team in ("Core Platform", "Product Design"):
        card = by_team[eligible_team]
        assert card["suppressed"] is False
        assert card["headcount"] >= 5
        assert card["risk_score"] is not None
        assert card["risk_band"] in ("low", "moderate", "elevated")
        assert len(card["contributing_factors"]) >= 2
        assert card["ai_narrative_insight"]
        assert card["protected_attributes_used"] is False

    # Small teams (< 5) are strictly Privacy-Shielded with zero numeric risk score or AI narrative
    for small_team in ("Legal & Compliance", "People Operations"):
        card = by_team[small_team]
        assert card["suppressed"] is True
        assert card["headcount"] < 5
        assert card["risk_score"] is None
        assert card["risk_band"] == "suppressed_privacy"
        assert card["contributing_factors"] == []
        assert card["ai_narrative_insight"] is None

    # Manager least-privilege scoping: Marcus Chen sees ONLY Core Platform (never Product Design or other teams)
    mgr_dash = client.get("/api/v1/retention/attrition/dashboard", headers=auth_headers(mgr["access_token"])).json()
    mgr_team_names = [t["team_name"] for t in mgr_dash["teams"]]
    assert mgr_team_names == ["Core Platform"]

    # Audit trail records attrition_dashboard READ and team_attrition_snapshot AI_SUGGEST, and entire hash chain verifies cleanly
    dashboard_audits = db_session.scalars(
        select(AuditLog).where(AuditLog.resource_type == "attrition_dashboard", AuditLog.action == "READ")
    ).all()
    assert len(dashboard_audits) >= 2

    ai_audits = db_session.scalars(
        select(AuditLog).where(AuditLog.resource_type == "team_attrition_snapshot", AuditLog.action == "AI_SUGGEST")
    ).all()
    assert len(ai_audits) >= 2

    verify_res = client.get("/api/v1/audit-logs/verify", headers=auth_headers(admin["access_token"]))
    assert verify_res.status_code == 200
    assert verify_res.json()["valid"] is True
