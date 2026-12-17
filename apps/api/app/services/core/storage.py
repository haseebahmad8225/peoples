"""Encrypted local file storage service for PeopleOS documents."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from app.config import get_settings
from app.core.crypto import get_field_cipher


def _storage_root() -> Path:
    root = Path(get_settings().storage_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_blob(data: bytes, *, encrypt: bool = True) -> tuple[str, str, int]:
    """Persist bytes to storage, returning (storage_key, sha256_checksum, original_size_bytes)."""
    checksum = hashlib.sha256(data).hexdigest()
    storage_key = f"{uuid.uuid4().hex}.bin"
    payload = get_field_cipher().encrypt_bytes(data) if encrypt else data
    (_storage_root() / storage_key).write_bytes(payload)
    return storage_key, checksum, len(data)


def read_blob(storage_key: str, *, encrypted: bool = True) -> bytes:
    path = _storage_root() / storage_key
    if not path.exists():
        raise FileNotFoundError(f"Document blob '{storage_key}' not found")
    raw = path.read_bytes()
    return get_field_cipher().decrypt_bytes(raw) if encrypted else raw


def delete_blob(storage_key: str) -> None:
    path = _storage_root() / storage_key
    if path.exists():
        path.unlink()


def extract_text_best_effort(data: bytes, mime_type: str) -> str | None:
    if mime_type.startswith("text/") or mime_type in ("application/json", "application/markdown"):
        try:
            return data.decode("utf-8", errors="replace")
        except Exception:
            return None
    return None
