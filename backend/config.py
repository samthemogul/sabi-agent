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
    metrics_token: str = os.getenv("METRICS_TOKEN", "")
    trust_proxy: bool = os.getenv("TRUST_PROXY", "").lower() in ("1", "true", "yes")  # set on Render

    # Email
    resend_api_key: str = os.getenv("RESEND_API_KEY", "")
    email_from: str = os.getenv("EMAIL_FROM", "Sabi <onboarding@resend.dev>")
    smtp_host: str = os.getenv("SMTP_HOST", "")

    # SMS: "termii" (Nigeria-first, DND route) or "twilio". Empty = SMS disabled.
    sms_provider: str = os.getenv("SMS_PROVIDER", "").lower()
    termii_api_key: str = os.getenv("TERMII_API_KEY", "")
    termii_base_url: str = os.getenv("TERMII_BASE_URL", "https://v3.api.termii.com").rstrip("/")
    termii_sender_id: str = os.getenv("TERMII_SENDER_ID", "")  # NCC-registered via Termii
    termii_channel: str = os.getenv("TERMII_CHANNEL", "dnd")  # "dnd" also reaches DND-listed numbers
    twilio_account_sid: str = os.getenv("TWILIO_ACCOUNT_SID", "")
    twilio_auth_token: str = os.getenv("TWILIO_AUTH_TOKEN", "")
    twilio_from: str = os.getenv("TWILIO_FROM", "")
    sms_daily_limit: int = int(os.getenv("SMS_DAILY_LIMIT", "20"))  # per user: SMS costs real money
    email_daily_limit: int = int(os.getenv("EMAIL_DAILY_LIMIT", "50"))  # per user: protects sender reputation

    # Google Workspace (Phase 3). OAuth "Web application" client from Google Cloud console.
    google_client_id: str = os.getenv("GOOGLE_CLIENT_ID", "")
    google_client_secret: str = os.getenv("GOOGLE_CLIENT_SECRET", "")
    # Fernet key for refresh tokens at rest. Generate:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    token_encryption_key: str = os.getenv("TOKEN_ENCRYPTION_KEY", "")
    # Where Google redirects back to (this API) and where we then send the user (the web app).
    public_api_url: str = os.getenv("PUBLIC_API_URL", "http://localhost:8000").rstrip("/")
    frontend_url: str = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")

    # Research agent + chat titles (Phase 4): Claude via the Anthropic API.
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    research_model: str = os.getenv("RESEARCH_MODEL", "claude-opus-5-5")
    research_effort: str = os.getenv("RESEARCH_EFFORT", "medium")  # low | medium | high
    research_max_seconds: int = int(os.getenv("RESEARCH_MAX_SECONDS", "240"))
    research_daily_limit: int = int(os.getenv("RESEARCH_DAILY_LIMIT", "15"))  # per user: research costs real money
    title_model: str = os.getenv("TITLE_MODEL", "claude-opus-5-5")

    # Web push (Phase 6). Generate once: python scripts/gen_vapid.py
    vapid_public_key: str = os.getenv("VAPID_PUBLIC_KEY", "")
    vapid_private_key: str = os.getenv("VAPID_PRIVATE_KEY", "")
    vapid_subject: str = os.getenv("VAPID_SUBJECT", "mailto:noreply@sabi.invalid")  # mailto: or https: URL
    push_scheduler: bool = os.getenv("PUSH_SCHEDULER", "on").lower() != "off"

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
        if not self.using_emulators and (not self.cors_origins or "*" in self.cors_origins):
            # Production must name its web app origins (e.g. https://sabi.vercel.app).
            raise RuntimeError("CORS_ORIGINS must list the app's origins in production (not '*')")
        if len(self.session_signing_key) < 32:
            raise RuntimeError("SESSION_SIGNING_KEY must be at least 32 characters")
        if not self.token_encryption_key:
            if self.using_emulators:
                # Deterministic dev-only key (valid Fernet format); never used with real tokens in prod.
                object.__setattr__(self, "token_encryption_key", "ZGV2LW9ubHktc2FiaS1rZXktMzJieXRlcy1sb25nISE=")
            elif self.google_client_id:
                raise RuntimeError("TOKEN_ENCRYPTION_KEY must be set when Google integration is enabled")

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)


settings = Settings()
settings.validate()
