"""Phase 3 test suite: Offer->E-Sign->Employee lifecycle, role checklists & document collection, compliance expiry alerts, grounded Policy Q&A."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.core import AuditLog, Person
from app.models.onboarding import Offer
from app.seed import DEMO_PASSWORD


def login_as(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> dict:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_offer_to_esign_to_employee_and_checklist_spawning(client: TestClient, db_session: Session):
    hr = login_as(client, "hr@peopleos.io")
    cand = login_as(client, "candidate@peopleos.io")
    emp = login_as(client, "employee@peopleos.io")

    # 1. Draft offer for Tariq cannot be sent before human HR approval
    hr_offers = client.get("/api/v1/offers", headers=auth_headers(hr["access_token"])).json()
    draft_offer = next(o for o in hr_offers if o["status"] == "draft")
    send_unapproved = client.post(f"/api/v1/offers/{draft_offer['id']}/send", headers=auth_headers(hr["access_token"]))
    assert send_unapproved.status_code == 422

    approved = client.post(f"/api/v1/offers/{draft_offer['id']}/approve", headers=auth_headers(hr["access_token"]))
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    sent = client.post(f"/api/v1/offers/{draft_offer['id']}/send", headers=auth_headers(hr["access_token"]))
    assert sent.status_code == 200
    assert sent.json()["status"] == "sent"
    assert sent.json()["offer_letter_sha256"] is not None

    # 2. Candidate Jordan Rivera sees ONLY their own sent offer
    cand_offers = client.get("/api/v1/offers", headers=auth_headers(cand["access_token"])).json()
    assert len(cand_offers) == 1
    jordan_offer = cand_offers[0]
    assert jordan_offer["person_name"] == "Jordan Rivera"
    assert jordan_offer["status"] == "sent"

    # Another user cannot sign Jordan's offer
    wrong_signer = client.post(
        f"/api/v1/offers/{jordan_offer['id']}/sign",
        headers=auth_headers(emp["access_token"]),
        json={"typed_full_name": "Priya Nair", "accepted_terms": True},
    )
    assert wrong_signer.status_code == 403

    # Must accept terms to e-sign
    no_consent = client.post(
        f"/api/v1/offers/{jordan_offer['id']}/sign",
        headers=auth_headers(cand["access_token"]),
        json={"typed_full_name": "Jordan Rivera", "accepted_terms": False},
    )
    assert no_consent.status_code == 422

    # Jordan e-signs with consent
    signed = client.post(
        f"/api/v1/offers/{jordan_offer['id']}/sign",
        headers=auth_headers(cand["access_token"]),
        json={"typed_full_name": "Jordan Rivera", "accepted_terms": True},
    )
    assert signed.status_code == 200
    signed_data = signed.json()
    assert signed_data["status"] == "signed"
    assert signed_data["signature_payload"]["typed_full_name"] == "Jordan Rivera"
    assert signed_data["signature_payload"]["document_sha256"] == jordan_offer["offer_letter_sha256"]

    # 3. HR confirms hire -> transitions Jordan from candidate -> employee and spawns Engineering checklist
    confirmed = client.post(
        f"/api/v1/offers/{jordan_offer['id']}/confirm-hire",
        headers=auth_headers(hr["access_token"]),
        json={"decision_reason": "E-signature verified and onboarding start date confirmed by HR."},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "hired"

    import uuid
    db_session.expire_all()
    jordan = db_session.get(Person, uuid.UUID(jordan_offer["person_id"]))
    assert jordan is not None
    assert jordan.lifecycle_stage == "employee"
    assert jordan.user is not None and jordan.user.system_role == "employee"

    # Re-login as Jordan (now an Employee!) and inspect spawned Engineering checklist tasks
    jordan_emp = login_as(client, "candidate@peopleos.io")
    assert jordan_emp["user"]["system_role"] == "employee"
    tasks_res = client.get("/api/v1/onboarding/tasks", headers=auth_headers(jordan_emp["access_token"]))
    assert tasks_res.status_code == 200
    tasks_body = tasks_res.json()
    assert tasks_body["total"] == 4  # 4 Engineering Onboarding Checklist items
    assert tasks_body["completed"] == 0

    # 4. Document-required task enforces document attachment
    id_task = next(t for t in tasks_body["items"] if t["required_document_category"] == "id_document")
    missing_doc = client.post(
        f"/api/v1/onboarding/tasks/{id_task['id']}/complete",
        headers=auth_headers(jordan_emp["access_token"]),
        json={},
    )
    assert missing_doc.status_code == 422

    # Upload encrypted ID doc and complete task with linked_document_id
    upload = client.post(
        "/api/v1/documents",
        headers=auth_headers(jordan_emp["access_token"]),
        data={"category": "id_document", "title": "Jordan_Passport_Scan.txt"},
        files={"file": ("passport.txt", b"VERIFIED_ID_DOCUMENT_SAMPLE", "text/plain")},
    )
    assert upload.status_code == 201
    doc_id = upload.json()["id"]

    completed = client.post(
        f"/api/v1/onboarding/tasks/{id_task['id']}/complete",
        headers=auth_headers(jordan_emp["access_token"]),
        json={"linked_document_id": doc_id},
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    assert completed.json()["linked_document_id"] == doc_id


def test_compliance_tracking_acknowledgment_and_expiry_alerts(client: TestClient):
    hr = login_as(client, "hr@peopleos.io")
    emp = login_as(client, "employee@peopleos.io")

    # HR sees both expiring_soon (Priya) and expired (Marcus) alerts
    alerts = client.get("/api/v1/compliance/alerts", headers=auth_headers(hr["access_token"]))
    assert alerts.status_code == 200
    statuses = {a["status"] for a in alerts.json()}
    assert "expiring_soon" in statuses
    assert "expired" in statuses

    # Employee sees own pending Data Privacy policy acknowledgment and acknowledges it
    emp_recs = client.get("/api/v1/compliance/records", headers=auth_headers(emp["access_token"])).json()
    pending_pol = next(r for r in emp_recs if r["item_code"] == "POL-PRIVACY-2026" and r["status"] == "pending")
    acked = client.post(
        f"/api/v1/compliance/records/{pending_pol['id']}/acknowledge",
        headers=auth_headers(emp["access_token"]),
    )
    assert acked.status_code == 200
    assert acked.json()["status"] == "acknowledged"
    assert acked.json()["acknowledged_at"] is not None

    # Renewing Priya's expiring-soon SOC 2 cert clears her expiry alert
    expiring_cert = next(r for r in emp_recs if r["status"] == "expiring_soon")
    renewed = client.post(
        f"/api/v1/compliance/records/{expiring_cert['id']}/certify",
        headers=auth_headers(emp["access_token"]),
        json={
            "issued_at": date.today().isoformat(),
            "expires_at": (date.today() + timedelta(days=365)).isoformat(),
        },
    )
    assert renewed.status_code == 200
    assert renewed.json()["status"] == "certified"

    emp_alerts_after = client.get("/api/v1/compliance/alerts", headers=auth_headers(emp["access_token"])).json()
    assert len(emp_alerts_after) == 0


def test_grounded_hr_policy_qa_citations_and_out_of_policy_refusal(client: TestClient, db_session: Session):
    emp = login_as(client, "employee@peopleos.io")
    cand = login_as(client, "candidate@peopleos.io")

    # Candidates cannot access internal HR Policy Q&A
    assert (
        client.post(
            "/api/v1/policy-qa/ask",
            headers=auth_headers(cand["access_token"]),
            json={"question": "How many weeks of parental leave?"},
        ).status_code
        == 403
    )

    # In-policy question 1: parental leave
    res1 = client.post(
        "/api/v1/policy-qa/ask",
        headers=auth_headers(emp["access_token"]),
        json={"question": "How many weeks of paid parental leave are full-time employees eligible for?"},
    )
    assert res1.status_code == 201
    body1 = res1.json()
    assert body1["grounded_only"] is True
    assert "16 weeks" in body1["answer"]
    assert len(body1["citations"]) >= 1
    assert "Leave" in body1["citations"][0]["title"]
    assert body1["confidence"] >= 0.55

    # In-policy question 2: home office stipend
    res2 = client.post(
        "/api/v1/policy-qa/ask",
        headers=auth_headers(emp["access_token"]),
        json={"question": "What is the home office equipment stipend for new hires?"},
    )
    assert res2.status_code == 201
    assert "$1,500" in res2.json()["answer"]
    assert len(res2.json()["citations"]) >= 1

    # Out-of-policy question: must refuse to speculate and return zero citations (even with generic 'reimbursement'/'policy')
    res3 = client.post(
        "/api/v1/policy-qa/ask",
        headers=auth_headers(emp["access_token"]),
        json={"question": "What is the company yacht reimbursement policy?"},
    )
    assert res3.status_code == 201
    body3 = res3.json()
    assert body3["citations"] == []
    assert body3["confidence"] == 0.0
    assert "could not find" in body3["answer"].lower()

    # Verify AI_SUGGEST audit trail recorded policy_qa invocations
    qa_audits = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "AI_SUGGEST", AuditLog.resource_type == "policy_qa")
    ).all()
    assert len(qa_audits) >= 3
