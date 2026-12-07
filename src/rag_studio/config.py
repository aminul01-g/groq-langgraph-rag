"""Runtime configuration, sourced exclusively from the environment."""

from __future__ import annotations

import base64
import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: os.environ.get("DATABASE_URL", "sqlite:///./data/rag_studio.db")
    )
    data_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("RAG_STUDIO_DATA_DIR", "data/rag_studio"))
    )
    jwt_secret: str = field(default_factory=lambda: os.environ.get("JWT_SECRET", ""))
    encryption_key_b64: str = field(
        default_factory=lambda: os.environ.get("APP_ENCRYPTION_KEY", "")
    )
    access_token_minutes: int = field(
        default_factory=lambda: int(os.environ.get("ACCESS_TOKEN_MINUTES", "30"))
    )
    refresh_token_days: int = field(
        default_factory=lambda: int(os.environ.get("REFRESH_TOKEN_DAYS", "7"))
    )
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            o.strip()
            for o in os.environ.get(
                "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if o.strip()
        )
    )
    max_upload_bytes: int = field(
        default_factory=lambda: int(os.environ.get("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
    )
    job_max_attempts: int = field(
        default_factory=lambda: int(os.environ.get("JOB_MAX_ATTEMPTS", "3"))
    )
    allow_private_urls: bool = field(default_factory=lambda: _bool("ALLOW_PRIVATE_URLS", False))
    rate_limit_per_minute: int = field(
        default_factory=lambda: int(os.environ.get("RATE_LIMIT_PER_MINUTE", "300"))
    )
    environment: str = field(default_factory=lambda: os.environ.get("APP_ENV", "development"))
    static_dir: Path | None = field(
        default_factory=lambda: (
            Path(os.environ["RAG_STUDIO_STATIC_DIR"])
            if os.environ.get("RAG_STUDIO_STATIC_DIR")
            else None
        )
    )

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def jwt_key(self) -> bytes:
        if self.jwt_secret:
            return self.jwt_secret.encode()
        if self.is_production:
            raise RuntimeError("JWT_SECRET must be set in production")
        return b"rag-studio-dev-jwt-secret-change-me"

    def encryption_key(self) -> bytes:
        if self.encryption_key_b64:
            raw = base64.b64decode(self.encryption_key_b64)
            if len(raw) != 32:
                raise RuntimeError("APP_ENCRYPTION_KEY must decode to exactly 32 bytes")
            return raw
        if self.is_production:
            raise RuntimeError("APP_ENCRYPTION_KEY must be set in production")
        return hashlib.sha256(b"rag-studio-dev-encryption-key-change-me").digest()


def generate_encryption_key() -> str:
    """Helper for operators: ``python -c 'from rag_studio.config import generate_encryption_key; print(generate_encryption_key())'``."""
    return base64.b64encode(os.urandom(32)).decode()
