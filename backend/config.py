"""Runtime settings, read once from the environment (backend/.env in development)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _list(name: str, default: str = "") -> list[str]:
    return [v.strip() for v in os.getenv(name, default).split(",") if v.strip()]


@dataclass(frozen=True)
class Settings:
    # Firebase / Firestore. With FIRESTORE_EMULATOR_HOST set, the SDKs talk to the local emulator
    # and need no credentials; in production GOOGLE_APPLICATION_CREDENTIALS points at the
    # service-account JSON (a Render secret file).
    firebase_project_id: str = os.getenv("FIREBASE_PROJECT_ID", "demo-sabi")
    firestore_emulator: str | None = os.getenv("FIRESTORE_EMULATOR_HOST") or None
    auth_emulator: str | None = os.getenv("FIREBASE_AUTH_EMULATOR_HOST") or None

    # Agent tool auth: static shared secret (X-Sabi-Secret) + per-session signed token (X-Sabi-Session).
    tool_secret: str = os.getenv("TOOL_SECRET", "")
    session_signing_key: str = os.getenv("SESSION_SIGNING_KEY", "")
    session_ttl_seconds: int = int(os.getenv("SESSION_TTL_SECONDS", str(2 * 60 * 60)))

    cors_origins: list[str] = field(default_factory=lambda: _list("CORS_ORIGINS", "*"))

    # Email
    resend_api_key: str = os.getenv("RESEND_API_KEY", "")
    email_from: str = os.getenv("EMAIL_FROM", "Sabi <onboarding@resend.dev>")
    smtp_host: str = os.getenv("SMTP_HOST", "")

    # Query bounds: no endpoint ever returns an unbounded list.
    default_page_size: int = 25
    max_page_size: int = 100

    @property
    def using_emulators(self) -> bool:
        return bool(self.firestore_emulator)

    def validate(self) -> None:
        if not self.session_signing_key:
            if self.using_emulators:
                object.__setattr__(self, "session_signing_key", "dev-only-insecure-signing-key-change-me-0123456789")
            else:
                raise RuntimeError("SESSION_SIGNING_KEY must be set in production")
        if len(self.session_signing_key) < 32:
            raise RuntimeError("SESSION_SIGNING_KEY must be at least 32 characters")


settings = Settings()
settings.validate()
