"""Field-level authenticated encryption (AES-256-GCM) and HMAC-SHA256 blind indexing."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.types import Text, TypeDecorator

from app.config import get_settings


class FieldCipher:
    """AES-256-GCM authenticated encryption with per-value 96-bit nonces and key versioning."""

    def __init__(self, key_b64: str | None = None, key_version: int | None = None) -> None:
        settings = get_settings()
        raw_b64 = key_b64 or settings.field_encryption_key
        decoded = base64.urlsafe_b64decode(raw_b64.encode("utf-8"))
        # Derive a deterministic 32-byte AES-256 key if the configured secret differs in length
        self._key = decoded if len(decoded) == 32 else hashlib.sha256(decoded).digest()
        self._version = key_version if key_version is not None else settings.field_encryption_key_version
        self._aesgcm = AESGCM(self._key)

    def encrypt_str(self, plaintext: str | None) -> str | None:
        if plaintext is None:
            return None
        nonce = os.urandom(12)
        ciphertext = self._aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
        packed = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
        return f"v{self._version}:{packed}"

    def decrypt_str(self, token: str | None) -> str | None:
        if token is None:
            return None
        if ":" not in token:
            raise ValueError("Invalid encrypted field format")
        _version_prefix, packed = token.split(":", 1)
        raw = base64.urlsafe_b64decode(packed.encode("ascii"))
        nonce, ciphertext = raw[:12], raw[12:]
        plaintext_bytes = self._aesgcm.decrypt(nonce, ciphertext, None)
        return plaintext_bytes.decode("utf-8")

    def encrypt_bytes(self, data: bytes) -> bytes:
        nonce = os.urandom(12)
        ciphertext = self._aesgcm.encrypt(nonce, data, None)
        return f"v{self._version}:".encode("ascii") + nonce + ciphertext

    def decrypt_bytes(self, blob: bytes) -> bytes:
        sep = blob.find(b":")
        if sep == -1:
            raise ValueError("Invalid encrypted blob format")
        payload = blob[sep + 1 :]
        nonce, ciphertext = payload[:12], payload[12:]
        return self._aesgcm.decrypt(nonce, ciphertext, None)


def get_field_cipher() -> FieldCipher:
    return FieldCipher()


def compute_blind_index(value: str | None) -> str | None:
    """Normalized HMAC-SHA256 blind index for exact-match lookups without decrypting."""
    if value is None or value.strip() == "":
        return None
    normalized = value.strip().lower().encode("utf-8")
    secret = get_settings().blind_index_secret.encode("utf-8")
    return hmac.new(secret, normalized, hashlib.sha256).hexdigest()


class EncryptedString(TypeDecorator[str]):
    """SQLAlchemy column type transparently encrypting/decrypting strings via AES-256-GCM."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect: Any) -> str | None:
        if value is None:
            return None
        return get_field_cipher().encrypt_str(str(value))

    def process_result_value(self, value: str | None, dialect: Any) -> str | None:
        if value is None:
            return None
        return get_field_cipher().decrypt_str(value)


class EncryptedJSON(TypeDecorator[dict[str, Any]]):
    """SQLAlchemy column type transparently encrypting/decrypting JSON payloads via AES-256-GCM."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        serialized = json.dumps(value, separators=(",", ":"), sort_keys=True)
        return get_field_cipher().encrypt_str(serialized)

    def process_result_value(self, value: str | None, dialect: Any) -> Any:
        if value is None:
            return None
        decrypted = get_field_cipher().decrypt_str(value)
        return json.loads(decrypted) if decrypted is not None else None
