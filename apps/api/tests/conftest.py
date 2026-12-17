"""Pytest fixtures backed by PostgreSQL test database (peopleos_test)."""

from __future__ import annotations

from collections.abc import Generator
import tempfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.core.database import get_db
from app.main import app
from app.seed import seed_database


@pytest.fixture(scope="session")
def test_engine():
    settings = get_settings()
    engine = create_engine(settings.test_database_url, pool_pre_ping=True, future=True)
    yield engine
    engine.dispose()


@pytest.fixture(scope="function")
def db_session(test_engine, monkeypatch) -> Generator[Session, None, None]:
    # Isolate document blob storage per test run
    tmp_storage = tempfile.mkdtemp(prefix="peopleos_test_storage_")
    monkeypatch.setattr(get_settings(), "storage_dir", tmp_storage)

    # Reset tables (temporarily disabling audit immutability trigger ONLY for clean test setup)
    with test_engine.begin() as conn:
        conn.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_immutable;"))
        conn.execute(
            text(
                "TRUNCATE TABLE team_attrition_snapshots, stay_exit_interviews, pulse_responses, pulse_surveys, "
                "interview_scorecards, interview_schedules, applications, job_postings, "
                "performance_reviews, one_on_one_notes, feedback_entries, goals, review_cycles, "
                "policy_qa_messages, person_compliance_records, compliance_items, "
                "onboarding_tasks, checklist_template_items, checklist_templates, offers, "
                "privacy_requests, retention_policies, document_chunks, documents, "
                "audit_logs, refresh_tokens, users, person_skills, skills, people, teams, roles, departments "
                "RESTART IDENTITY CASCADE;"
            )
        )
        conn.execute(text("ALTER TABLE audit_logs ENABLE TRIGGER trg_audit_logs_immutable;"))

    TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = TestingSessionLocal()
    seed_database(session)
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="function")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
