"""Compliance expiry alert scanner."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.onboarding import PersonComplianceRecord


def refresh_compliance_expiry_statuses(db: Session, *, alert_window_days: int = 30) -> dict[str, Any]:
    """Scan compliance records with expires_at and mark expiring_soon / expired items."""
    today = date.today()
    threshold = today + timedelta(days=alert_window_days)
    now = datetime.now(timezone.utc)

    records = db.scalars(
        select(PersonComplianceRecord).where(PersonComplianceRecord.expires_at.is_not(None))
    ).all()

    expired_count = 0
    expiring_soon_count = 0

    for rec in records:
        if rec.expires_at is None:
            continue
        if rec.expires_at < today:
            if rec.status != "expired":
                rec.status = "expired"
                rec.last_alert_sent_at = now
            expired_count += 1
        elif rec.expires_at <= threshold:
            if rec.status not in ("expiring_soon", "expired"):
                rec.status = "expiring_soon"
                rec.last_alert_sent_at = now
            expiring_soon_count += 1

    db.flush()
    return {
        "scanned": len(records),
        "expired": expired_count,
        "expiring_soon": expiring_soon_count,
        "scanned_at": now.isoformat(),
    }
