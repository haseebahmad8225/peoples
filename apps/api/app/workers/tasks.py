"""Core background tasks for GDPR export/erasure and data retention sweeps."""

from __future__ import annotations

import uuid

from app.core.database import SessionLocal
from app.services.core.privacy_service import execute_privacy_request, run_retention_sweep
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.process_privacy_request_task")
def process_privacy_request_task(request_id: str, approver_user_id: str | None = None) -> dict:
    db = SessionLocal()
    try:
        result = execute_privacy_request(
            db,
            request_id=uuid.UUID(request_id),
            approver_user_id=uuid.UUID(approver_user_id) if approver_user_id else None,
        )
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.run_retention_sweep_task")
def run_retention_sweep_task() -> dict:
    db = SessionLocal()
    try:
        summary = run_retention_sweep(db)
        db.commit()
        return summary
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.scan_compliance_expiry_alerts_task")
def scan_compliance_expiry_alerts_task() -> dict:
    from app.services.onboarding.compliance_service import refresh_compliance_expiry_statuses

    db = SessionLocal()
    try:
        summary = refresh_compliance_expiry_statuses(db)
        db.commit()
        return summary
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.recompute_attrition_snapshots_task")
def recompute_attrition_snapshots_task() -> dict:
    from app.services.retention.analytics import recompute_team_attrition_snapshots

    db = SessionLocal()
    try:
        snaps = recompute_team_attrition_snapshots(db)
        db.commit()
        return {"teams_computed": len(snaps), "eligible": sum(1 for s in snaps if s.eligible_for_display)}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
