"""Password hashing, JWTs, credential encryption, API-key helpers.

Design rules:
- Passwords: Argon2id (argon2-cffi) with OWASP-current defaults.
- Access tokens: short-lived HS256 JWTs carrying ``user_id`` + ``session_id``.
- Refresh tokens: opaque random strings; only their SHA-256 hash is stored,
  in a revocable session row, and rotation issues a new pair.
- Provider API keys: AES-256-GCM encrypted at rest (nonce prepended);
  plaintext is never returned by the API and never logged.
- Platform API keys: shown once at creation; only SHA-256 hash + prefix stored.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_ph = PasswordHasher()


def hash_password(raw: str) -> str:
    return _ph.hash(raw)


def verify_password(raw: str, stored: str) -> bool:
    try:
        return _ph.verify(stored, raw)
    except (VerifyMismatchError, Exception):  # malformed hash == mismatch
        return False


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64url(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def create_access_token(user_id: str, session_id: str, *, secret: bytes, ttl_minutes: int) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "sid": session_id,
        "iat": now,
        "exp": now + ttl_minutes * 60,
        "jti": uuid.uuid4().hex,
    }
    signing_input = f"{_b64url(json.dumps(header, separators=(',', ':')).encode())}.{_b64url(json.dumps(payload, separators=(',', ':')).encode())}"
    sig = hmac.new(secret, signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url(sig)}"


def decode_access_token(token: str, *, secret: bytes) -> dict[str, Any]:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("malformed token")
    signing_input = ".".join(parts[:2])
    expected = hmac.new(secret, signing_input.encode(), hashlib.sha256).digest()
    given = _unb64url(parts[2])
    if not hmac.compare_digest(expected, given):
        raise ValueError("bad signature")
    payload = json.loads(_unb64url(parts[1]))
    if int(payload.get("exp", 0)) < int(time.time()):
        raise ValueError("token expired")
    return payload


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def encrypt_secret(plaintext: str, *, key: bytes) -> str:
    if not plaintext:
        return ""
    nonce = secrets.token_bytes(12)
    ct = AESGCM(key).encrypt(nonce, plaintext.encode(), None)
    return base64.b64encode(nonce + ct).decode()


def decrypt_secret(stored: str, *, key: bytes) -> str:
    if not stored:
        return ""
    raw = base64.b64decode(stored)
    nonce, ct = raw[:12], raw[12:]
    try:
        return AESGCM(key).decrypt(nonce, ct, None).decode()
    except InvalidTag as exc:
        raise ValueError(
            "stored credential cannot be decrypted (wrong APP_ENCRYPTION_KEY?)"
        ) from exc


def generate_api_key() -> tuple[str, str, str]:
    """Return (plaintext, key_hash, prefix). Plaintext is shown exactly once."""
    plaintext = "rsk_" + secrets.token_urlsafe(32)
    return plaintext, hash_token(plaintext), plaintext[:12]


def generate_reset_token() -> str:
    return secrets.token_urlsafe(32)


def redact(text: str, secrets_to_hide: list[str]) -> str:
    out = text or ""
    for secret in secrets_to_hide:
        if secret:
            out = out.replace(secret, "***")
    return out
