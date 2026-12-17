"""Phase 4 test suite: OKRs, feedback visibility, AES-256-GCM 1:1 private notes, least-privilege scoping, and human-edited AI review gate."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.core import AuditLog, Person
from app.seed import DEMO_PASSWORD


def login_as(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> dict:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_goals_okr_progress_rollup_and_least_privilege_scoping(client: TestClient, db_session: Session):
    emp = login_as(client, "employee@peopleos.io")
    mgr = login_as(client, "manager@peopleos.io")
    hr = login_as(client, "hr@peopleos.io")

    # Employee creates own OKR with 2 key results -> 25% initial rollup
    created = client.post(
        "/api/v1/performance/goals",
        headers=auth_headers(emp["access_token"]),
        json={
            "title": "Improve API Observability",
            "key_results": [
                {"id": "k1", "title": "Add structured traces", "target": 100, "current": 50, "unit": "%"},
                {"id": "k2", "title": "Document alert runbooks", "target": 4, "current": 0, "unit": "docs"},
            ],
        },
    )
    assert created.status_code == 201
    goal_id = created.json()["id"]
    assert created.json()["progress_pct"] == 25.0

    # Updating both KRs to target auto-computes 100% and marks completed
    updated = client.patch(
        f"/api/v1/performance/goals/{goal_id}",
        headers=auth_headers(emp["access_token"]),
        json={
            "key_results": [
                {"id": "k1", "title": "Add structured traces", "target": 100, "current": 100, "unit": "%"},
                {"id": "k2", "title": "Document alert runbooks", "target": 4, "current": 4, "unit": "docs"},
            ]
        },
    )
    assert updated.status_code == 200
    assert updated.json()["progress_pct"] == 100.0
    assert updated.json()["status"] == "completed"

    # Manager cannot create a goal for a non-report (e.g., Claire Beaumont in Legal)
    claire = db_session.scalar(select(Person).where(Person.work_email == "claire.beaumont@peopleos.io"))
    assert claire is not None
    denied = client.post(
        "/api/v1/performance/goals",
        headers=auth_headers(mgr["access_token"]),
        json={"owner_person_id": str(claire.id), "title": "Unauthorized cross-org goal"},
    )
    assert denied.status_code == 403

    # HR can view all goals
    hr_goals = client.get("/api/v1/performance/goals", headers=auth_headers(hr["access_token"]))
    assert hr_goals.status_code == 200
    assert len(hr_goals.json()) >= 4


def test_feedback_visibility_and_encrypted_one_on_one_private_notes(client: TestClient, db_session: Session):
    emp = login_as(client, "employee@peopleos.io")
    mgr = login_as(client, "manager@peopleos.io")

    # 1. Feedback visibility: Employee NEVER sees private_to_manager feedback about themselves
    emp_fb = client.get("/api/v1/performance/feedback", headers=auth_headers(emp["access_token"])).json()
    assert all(f["visibility"] != "private_to_manager" for f in emp_fb)
    assert any("AES-256-GCM" in f["content"] for f in emp_fb)  # public_team praise is visible

    mgr_fb = client.get("/api/v1/performance/feedback", headers=auth_headers(mgr["access_token"])).json()
    assert any(f["visibility"] == "private_to_manager" for f in mgr_fb)

    # 2. 1:1 Private Notes: encrypted in raw PostgreSQL & hidden from Employee
    mgr_notes = client.get("/api/v1/performance/one-on-ones", headers=auth_headers(mgr["access_token"])).json()
    assert len(mgr_notes) >= 1
    seeded_note = mgr_notes[0]
    assert seeded_note["can_view_private_notes"] is True
    assert "CONFIDENTIAL MANAGER NOTE" in (seeded_note["manager_private_notes"] or "")

    # Raw DB check confirms AES-256-GCM ciphertext at rest
    raw_enc = db_session.execute(
        text("SELECT manager_private_notes_enc FROM one_on_one_notes WHERE id = :nid"),
        {"nid": seeded_note["id"]},
    ).scalar_one()
    assert raw_enc.startswith("v1:")
    assert "CONFIDENTIAL MANAGER NOTE" not in raw_enc

    # Employee sees shared notes ONLY — manager_private_notes strictly None
    emp_notes = client.get("/api/v1/performance/one-on-ones", headers=auth_headers(emp["access_token"])).json()
    emp_note = next(n for n in emp_notes if n["id"] == seeded_note["id"])
    assert emp_note["can_view_private_notes"] is False
    assert emp_note["manager_private_notes"] is None
    assert emp_note["shared_notes"] is not None

    # Employee attempting to overwrite manager_private_notes is blocked with 403
    tamper = client.patch(
        f"/api/v1/performance/one-on-ones/{seeded_note['id']}",
        headers=auth_headers(emp["access_token"]),
        json={"manager_private_notes": "Employee trying to overwrite private note"},
    )
    assert tamper.status_code == 403


def test_ai_review_draft_human_edit_and_approval_gate(client: TestClient, db_session: Session):
    mgr = login_as(client, "manager@peopleos.io")
    emp = login_as(client, "employee@peopleos.io")
    hr = login_as(client, "hr@peopleos.io")

    # Manager sees ONLY reports' reviews (plus own if any) — verify Priya Nair's review is present
    mgr_reviews = client.get("/api/v1/performance/reviews", headers=auth_headers(mgr["access_token"])).json()
    priya_rev = next(r for r in mgr_reviews if r["subject_name"] == "Priya Nair")
    assert priya_rev["status"] == "self_submitted"

    # Manager cannot draft a review for a non-report (e.g., Devon Price in Legal)
    all_reviews = client.get("/api/v1/performance/reviews", headers=auth_headers(hr["access_token"])).json()
    devon_rev = next(r for r in all_reviews if r["subject_name"] == "Devon Price")
    assert (
        client.post(f"/api/v1/performance/reviews/{devon_rev['id']}/ai-draft", headers=auth_headers(mgr["access_token"])).status_code
        == 403
    )

    # 1. Manager triggers AI draft -> generates suggestion + visible reasoning + AI_SUGGEST audit
    drafted = client.post(
        f"/api/v1/performance/reviews/{priya_rev['id']}/ai-draft",
        headers=auth_headers(mgr["access_token"]),
    )
    assert drafted.status_code == 200
    draft_body = drafted.json()
    assert draft_body["status"] == "ai_draft_ready"
    assert draft_body["ai_draft_summary"] is not None
    assert draft_body["ai_draft_reasoning"]["protected_attributes_used"] is False
    assert draft_body["ai_draft_reasoning"]["requires_human_edit_and_approval"] is True

    # Employee must NOT see raw internal AI draft before manager edits/approves/shares
    emp_reviews = client.get("/api/v1/performance/reviews", headers=auth_headers(emp["access_token"])).json()
    emp_priya = next(r for r in emp_reviews if r["id"] == priya_rev["id"])
    assert emp_priya["ai_draft_summary"] is None
    assert emp_priya["manager_final_summary"] is None

    # 2. Approving without editing MUST fail with 422
    approve_unedited = client.post(
        f"/api/v1/performance/reviews/{priya_rev['id']}/approve",
        headers=auth_headers(mgr["access_token"]),
    )
    assert approve_unedited.status_code == 422

    # 3. Rubber-stamping the raw AI draft verbatim MUST STILL fail approval with 422
    verbatim_save = client.patch(
        f"/api/v1/performance/reviews/{priya_rev['id']}/manager-edit",
        headers=auth_headers(mgr["access_token"]),
        json={
            "manager_final_summary": draft_body["ai_draft_summary"],
            "rating": 5,
            "promotion_recommended": True,
        },
    )
    assert verbatim_save.status_code == 200
    assert verbatim_save.json()["manager_edited_from_draft"] is False

    approve_verbatim = client.post(
        f"/api/v1/performance/reviews/{priya_rev['id']}/approve",
        headers=auth_headers(mgr["access_token"]),
    )
    assert approve_verbatim.status_code == 422
    assert approve_verbatim.json()["error"]["code"] == "REVIEW_REQUIRES_MANAGER_EDIT"

    # Sharing before approval MUST also fail
    assert (
        client.post(f"/api/v1/performance/reviews/{priya_rev['id']}/share", headers=auth_headers(mgr["access_token"])).status_code
        == 422
    )

    # 4. Manager meaningfully edits the summary, approves (human DECISION audit), and shares
    edited_text = (
        "Priya delivered standout impact across Core Platform security architecture this half, owning "
        "field-level AES-256-GCM encryption and immutable audit triggers with zero regressions while "
        "mentoring two engineers. Strongly recommended for IC5 Staff Engineer promotion."
    )
    saved = client.patch(
        f"/api/v1/performance/reviews/{priya_rev['id']}/manager-edit",
        headers=auth_headers(mgr["access_token"]),
        json={"manager_final_summary": edited_text, "rating": 5, "promotion_recommended": True},
    )
    assert saved.status_code == 200
    assert saved.json()["manager_edited_from_draft"] is True

    approved = client.post(
        f"/api/v1/performance/reviews/{priya_rev['id']}/approve",
        headers=auth_headers(mgr["access_token"]),
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    shared = client.post(
        f"/api/v1/performance/reviews/{priya_rev['id']}/share",
        headers=auth_headers(mgr["access_token"]),
    )
    assert shared.status_code == 200
    assert shared.json()["status"] == "shared_with_employee"

    # 5. Employee now sees manager's approved final summary & rating (still NEVER raw ai_draft_summary) and acknowledges
    emp_after = client.get("/api/v1/performance/reviews", headers=auth_headers(emp["access_token"])).json()
    emp_shared = next(r for r in emp_after if r["id"] == priya_rev["id"])
    assert emp_shared["manager_final_summary"] == edited_text
    assert emp_shared["rating"] == 5
    assert emp_shared["ai_draft_summary"] is None

    acked = client.post(
        f"/api/v1/performance/reviews/{priya_rev['id']}/acknowledge",
        headers=auth_headers(emp["access_token"]),
    )
    assert acked.status_code == 200
    assert acked.json()["status"] == "acknowledged"

    # Verify both AI_SUGGEST and human DECISION audit entries exist
    ai_audits = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "AI_SUGGEST", AuditLog.resource_type == "performance_review")
    ).all()
    dec_audits = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "DECISION", AuditLog.resource_type == "performance_review_approval")
    ).all()
    assert len(ai_audits) >= 1
    assert len(dec_audits) >= 1
