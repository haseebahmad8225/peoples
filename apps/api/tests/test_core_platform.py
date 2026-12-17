"""Phase 2 test suite: Auth/JWT, AES-256-GCM encryption, immutable audit log, least-privilege RBAC, lifecycle, GDPR, LLM guardrails."""

from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.privacy import PrivacyViolationError, apply_complement_suppression, is_group_privacy_eligible
from app.models.core import AuditLog, Person
from app.seed import DEMO_PASSWORD
from app.services.llm import get_llm_service


def login_as(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> dict:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_auth_login_refresh_rotation_and_logout(client: TestClient):
    tokens = login_as(client, "admin@peopleos.io")
    assert tokens["user"]["system_role"] == "admin"

    me = client.get("/api/v1/auth/me", headers=auth_headers(tokens["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == "admin@peopleos.io"

    # Refresh rotates the refresh token
    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]

    # Reusing the rotated old refresh token must fail
    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert reused.status_code == 401

    # Logout revokes current refresh token
    out = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": new_tokens["refresh_token"]},
        headers=auth_headers(new_tokens["access_token"]),
    )
    assert out.status_code == 204
    after_logout = client.post("/api/v1/auth/refresh", json={"refresh_token": new_tokens["refresh_token"]})
    assert after_logout.status_code == 401


def test_public_registration_restricted_to_candidate(client: TestClient):
    # Attempting to self-register as admin must be rejected
    bad = client.post(
        "/api/v1/auth/register",
        json={
            "email": "attacker@example.com",
            "password": "Password123!",
            "first_name": "Bad",
            "last_name": "Actor",
            "system_role": "admin",
        },
    )
    assert bad.status_code == 403

    good = client.post(
        "/api/v1/auth/register",
        json={
            "email": "new.candidate@example.com",
            "password": "Password123!",
            "first_name": "Sam",
            "last_name": "Taylor",
            "system_role": "candidate",
        },
    )
    assert good.status_code == 201
    assert good.json()["user"]["system_role"] == "candidate"
    assert good.json()["user"]["lifecycle_stage"] == "candidate"


def test_field_level_encryption_at_rest_in_postgres(client: TestClient, db_session: Session):
    admin = login_as(client, "admin@peopleos.io")
    secret_ssn = "SSN-999-88-7766"
    secret_email = "cipher.check@personal.org"

    created = client.post(
        "/api/v1/people",
        headers=auth_headers(admin["access_token"]),
        json={
            "first_name": "Cipher",
            "last_name": "Check",
            "lifecycle_stage": "candidate",
            "sensitive": {
                "personal_email": secret_email,
                "national_id": secret_ssn,
                "date_of_birth": "1990-01-01",
                "compensation": {"currency": "USD", "base_salary": 185000},
            },
        },
    )
    assert created.status_code == 201
    person_id = created.json()["id"]

    # Raw SQL inspection must NEVER contain plaintext PII — only versioned AES-256-GCM ciphertext
    row = db_session.execute(
        text(
            "SELECT personal_email_enc, national_id_enc, date_of_birth_enc, compensation_enc, national_id_hash "
            "FROM people WHERE id = :pid"
        ),
        {"pid": person_id},
    ).one()
    for col in row[:4]:
        assert col is not None
        assert col.startswith("v1:")
        assert secret_ssn not in col
        assert secret_email not in col
        assert "1990-01-01" not in col
        assert "185000" not in col
    assert row[4] is not None and len(row[4]) == 64  # HMAC-SHA256 blind index

    # Audited reveal via API decrypts properly and emits a READ audit entry
    revealed = client.get(
        f"/api/v1/people/{person_id}?include_sensitive=true",
        headers=auth_headers(admin["access_token"]),
    )
    assert revealed.status_code == 200
    assert revealed.json()["sensitive"]["national_id"] == secret_ssn
    assert revealed.json()["sensitive"]["personal_email"] == secret_email

    # Verify audit log recorded READ without leaking plaintext values
    audit_rows = db_session.scalars(
        select(AuditLog).where(AuditLog.resource_type == "person_sensitive_pii", AuditLog.resource_id == person_id)
    ).all()
    assert len(audit_rows) == 1
    assert audit_rows[0].action == "READ"
    assert secret_ssn not in json.dumps(audit_rows[0].diff_redacted)


def test_audit_log_immutability_trigger_and_hash_chain(client: TestClient, db_session: Session):
    admin = login_as(client, "admin@peopleos.io")
    verify = client.get("/api/v1/audit-logs/verify", headers=auth_headers(admin["access_token"]))
    assert verify.status_code == 200
    assert verify.json()["valid"] is True
    assert verify.json()["checked_count"] >= 3

    # Attempting UPDATE or DELETE on audit_logs must be blocked by PostgreSQL trigger
    with pytest.raises(ProgrammingError, match="audit_logs is append-only and immutable"):
        db_session.execute(text("UPDATE audit_logs SET action = 'TAMPERED' WHERE id = 1"))
    db_session.rollback()

    with pytest.raises(ProgrammingError, match="audit_logs is append-only and immutable"):
        db_session.execute(text("DELETE FROM audit_logs WHERE id = 1"))
    db_session.rollback()


def test_least_privilege_rbac_manager_employee_candidate(client: TestClient, db_session: Session):
    # 1. Manager sees strictly self + Core Platform reports (6 people total: Marcus + 5 reports)
    mgr = login_as(client, "manager@peopleos.io")
    mgr_list = client.get("/api/v1/people?page_size=50", headers=auth_headers(mgr["access_token"]))
    assert mgr_list.status_code == 200
    names = {p["full_name"] for p in mgr_list.json()["items"]}
    assert "Marcus Chen" in names
    assert "Priya Nair" in names
    assert len(names) == 6
    # Manager must NOT see Product Design or Legal employees or Candidates
    assert "Hannah Lindqvist" not in names
    assert "Claire Beaumont" not in names
    assert "Jordan Rivera" not in names

    # Direct fetch of a non-report must return 403 FORBIDDEN_SCOPE
    hannah = db_session.scalar(select(Person).where(Person.work_email == "hannah.lindqvist@peopleos.io"))
    assert hannah is not None
    denied = client.get(f"/api/v1/people/{hannah.id}", headers=auth_headers(mgr["access_token"]))
    assert denied.status_code == 403

    # Manager can view report's compensation/emergency_contact, NOT SSN/DOB/bank
    priya = db_session.scalar(select(Person).where(Person.work_email == "employee@peopleos.io"))
    assert priya is not None
    report_pii = client.get(
        f"/api/v1/people/{priya.id}?include_sensitive=true",
        headers=auth_headers(mgr["access_token"]),
    )
    assert report_pii.status_code == 200
    sens = report_pii.json()["sensitive"]
    assert "compensation" in sens
    assert "national_id" not in sens
    assert "date_of_birth" not in sens

    # 2. Employee can view own PII, cannot view manager's PII, cannot view audit logs
    emp = login_as(client, "employee@peopleos.io")
    own = client.get(f"/api/v1/people/{priya.id}?include_sensitive=true", headers=auth_headers(emp["access_token"]))
    assert own.status_code == 200
    assert own.json()["sensitive"]["personal_email"] is not None

    marcus = db_session.scalar(select(Person).where(Person.work_email == "manager@peopleos.io"))
    assert marcus is not None
    other_pii = client.get(
        f"/api/v1/people/{marcus.id}?include_sensitive=true",
        headers=auth_headers(emp["access_token"]),
    )
    assert other_pii.status_code == 403
    assert client.get("/api/v1/audit-logs", headers=auth_headers(emp["access_token"])).status_code == 403

    # 3. Candidate sees only self and cannot view org tree
    cand = login_as(client, "candidate@peopleos.io")
    cand_list = client.get("/api/v1/people", headers=auth_headers(cand["access_token"]))
    assert cand_list.status_code == 200
    assert cand_list.json()["total"] == 1
    assert client.get("/api/v1/org/tree", headers=auth_headers(cand["access_token"])).status_code == 403


def test_unified_person_lifecycle_transitions_and_gdpr_export_delete(client: TestClient, db_session: Session):
    hr = login_as(client, "hr@peopleos.io")
    cand_person = db_session.scalar(select(Person).where(Person.first_name == "Jordan", Person.last_name == "Rivera"))
    assert cand_person is not None
    assert cand_person.lifecycle_stage == "candidate"

    # Candidate -> Employee (human-gated with decision_reason)
    hired = client.post(
        f"/api/v1/people/{cand_person.id}/transition",
        headers=auth_headers(hr["access_token"]),
        json={"target_stage": "employee", "decision_reason": "Signed offer verified by HR Business Partner."},
    )
    assert hired.status_code == 200
    assert hired.json()["lifecycle_stage"] == "employee"
    assert hired.json()["hire_date"] is not None

    # Employee -> Alumni
    offboarded = client.post(
        f"/api/v1/people/{cand_person.id}/transition",
        headers=auth_headers(hr["access_token"]),
        json={"target_stage": "alumni", "decision_reason": "Voluntary resignation completed exit checklist."},
    )
    assert offboarded.status_code == 200
    assert offboarded.json()["lifecycle_stage"] == "alumni"
    assert offboarded.json()["termination_date"] is not None

    # GDPR Export
    exp_req = client.post(
        "/api/v1/privacy/requests",
        headers=auth_headers(hr["access_token"]),
        json={"person_id": str(cand_person.id), "request_type": "export", "notes": "Subject access request"},
    )
    assert exp_req.status_code == 201
    req_id = exp_req.json()["id"]
    approved = client.post(f"/api/v1/privacy/requests/{req_id}/approve", headers=auth_headers(hr["access_token"]))
    assert approved.status_code == 200
    assert approved.json()["status"] == "completed"

    downloaded = client.get(f"/api/v1/privacy/requests/{req_id}/download", headers=auth_headers(hr["access_token"]))
    assert downloaded.status_code == 200
    bundle = downloaded.json()
    assert bundle["person"]["first_name"] == "Jordan"
    assert bundle["person"]["personal_email"] == "candidate@peopleos.io"

    # GDPR Erasure / Cryptographic Anonymization
    del_req = client.post(
        "/api/v1/privacy/requests",
        headers=auth_headers(hr["access_token"]),
        json={"person_id": str(cand_person.id), "request_type": "delete", "notes": "Right to be forgotten"},
    )
    del_id = del_req.json()["id"]
    erased = client.post(f"/api/v1/privacy/requests/{del_id}/approve", headers=auth_headers(hr["access_token"]))
    assert erased.status_code == 200
    assert erased.json()["status"] == "completed"

    db_session.expire_all()
    refreshed = db_session.get(Person, cand_person.id)
    assert refreshed is not None
    assert refreshed.status == "anonymized"
    assert refreshed.personal_email_enc is None
    assert refreshed.national_id_enc is None

    # Audit chain remains cryptographically valid after erasure!
    verify = client.get("/api/v1/audit-logs/verify", headers=auth_headers(hr["access_token"]))
    assert verify.status_code == 200
    assert verify.json()["valid"] is True


def test_llm_service_blocks_protected_attributes_and_privacy_group_size(db_session: Session):
    llm = get_llm_service()
    # Forbidden protected attributes MUST raise PrivacyViolationError
    for bad_key in ("age", "gender", "race", "date_of_birth", "national_id"):
        with pytest.raises(PrivacyViolationError):
            llm.suggest(
                task="resume_match",
                system_prompt="Score candidate",
                payload={"required_skills": ["Python"], "candidate_meta": {bad_key: "redacted"}},
                db=db_session,
            )

    # Clean non-protected payload succeeds and returns visible reasoning + requires_human_decision=True
    suggestion = llm.suggest(
        task="resume_match",
        system_prompt="Match anonymized resume",
        payload={"required_skills": ["Python", "FastAPI"], "anonymized_resume_text": "Experienced in Python and FastAPI."},
        db=db_session,
    )
    assert suggestion.requires_human_decision is True
    assert "Python" in suggestion.reasoning.title() or "python" in suggestion.reasoning.lower()

    # Minimum group size 5 & complement suppression
    assert is_group_privacy_eligible(4) is False
    assert is_group_privacy_eligible(5) is True
    # Complement suppression prevents deducing a single small team (3) from a department rollup
    suppressed = apply_complement_suppression({"core_platform": 7, "product_design": 6, "legal": 3}, min_size=5)
    assert "legal" in suppressed
    assert "product_design" in suppressed  # smallest eligible sibling suppressed as complement
    assert "core_platform" not in suppressed
