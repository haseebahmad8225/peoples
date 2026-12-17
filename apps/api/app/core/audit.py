"""Immutable hash-chained audit logging service with PII redaction and chain verification."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.core import AuditLog, User

GENESIS_HASH = "0" * 64

SENSITIVE_FIELD_NAMES: frozenset[str] = frozenset(
    {
        "personal_email",
        "personal_email_enc",
        "phone",
        "phone_enc",
        "home_address",
        "home_address_enc",
        "date_of_birth",
        "date_of_birth_enc",
        "national_id",
        "national_id_enc",
        "bank_details",
        "bank_details_enc",
        "emergency_contact",
        "emergency_contact_enc",
        "compensation",
        "compensation_enc",
        "password",
        "password_hash",
        "refresh_token",
        "manager_private_notes_enc",
        "structured_notes_enc",
    }
)


def redact_diff(data: dict[str, Any] | None) -> dict[str, Any]:
    """Strip plaintext sensitive/encrypted field values before storing in audit_logs."""
    if not data:
        return {}
    redacted: dict[str, Any] = {}
    for key, value in data.items():
        if str(key).lower() in SENSITIVE_FIELD_NAMES:
            redacted[key] = "[ENCRYPTED_REDACTED]"
        elif isinstance(value, dict):
            redacted[key] = redact_diff(value)
        else:
            redacted[key] = value
    return redacted


def _compute_entry_hash(
    prev_hash: str,
    occurred_at: datetime,
    actor_user_id: uuid.UUID | None,
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: str,
    target_person_id: uuid.UUID | None,
    diff_redacted: dict[str, Any],
) -> str:
    canonical_payload = json.dumps(
        {
            "prev_hash": prev_hash,
            "occurred_at": occurred_at.astimezone(timezone.utc).isoformat(),
            "actor_user_id": str(actor_user_id) if actor_user_id else None,
            "actor_role": actor_role,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "target_person_id": str(target_person_id) if target_person_id else None,
            "diff_redacted": diff_redacted,
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()


def record_audit(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str | uuid.UUID,
    actor: User | None = None,
    actor_role: str | None = None,
    target_person_id: uuid.UUID | None = None,
    diff: dict[str, Any] | None = None,
    request: Request | None = None,
) -> AuditLog:
    """Append a tamper-evident, hash-chained audit record."""
    latest_hash = db.scalar(
        select(AuditLog.entry_hash).order_by(AuditLog.id.desc()).limit(1).with_for_update()
    )
    prev_hash = latest_hash or GENESIS_HASH
    occurred_at = datetime.now(timezone.utc)
    resolved_role = actor_role or (actor.system_role if actor else "system")
    actor_id = actor.id if actor else None
    clean_diff = redact_diff(diff)
    res_id_str = str(resource_id)

    ip_address = None
    user_agent = None
    request_id = None
    if request is not None:
        ip_address = request.client.host if request.client else None
        user_agent = (request.headers.get("user-agent") or "")[:255] or None
        request_id = getattr(request.state, "request_id", None)

    entry_hash = _compute_entry_hash(
        prev_hash=prev_hash,
        occurred_at=occurred_at,
        actor_user_id=actor_id,
        actor_role=resolved_role,
        action=action,
        resource_type=resource_type,
        resource_id=res_id_str,
        target_person_id=target_person_id,
        diff_redacted=clean_diff,
    )

    entry = AuditLog(
        occurred_at=occurred_at,
        actor_user_id=actor_id,
        actor_role=resolved_role,
        action=action,
        resource_type=resource_type,
        resource_id=res_id_str,
        target_person_id=target_person_id,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
        diff_redacted=clean_diff,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
    )
    db.add(entry)
    db.flush()
    return entry


def verify_audit_chain(db: Session) -> dict[str, Any]:
    """Walk the entire audit_logs hash chain to detect any tampering."""
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.asc())).all()
    expected_prev = GENESIS_HASH
    for row in rows:
        if row.prev_hash != expected_prev:
            return {"valid": False, "checked_count": len(rows), "broken_at_id": row.id}
        recomputed = _compute_entry_hash(
            prev_hash=row.prev_hash,
            occurred_at=row.occurred_at,
            actor_user_id=row.actor_user_id,
            actor_role=row.actor_role,
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            target_person_id=row.target_person_id,
            diff_redacted=row.diff_redacted,
        )
        if recomputed != row.entry_hash:
            return {"valid": False, "checked_count": len(rows), "broken_at_id": row.id}
        expected_prev = row.entry_hash
    return {"valid": True, "checked_count": len(rows), "broken_at_id": None}
