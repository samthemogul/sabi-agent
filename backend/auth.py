"""Authentication.

Two credentials, two audiences:

* **Firebase ID token** (Authorization: Bearer <idToken>) — proves a signed-in app user.
  Used by the app's own /api/* calls.
* **Session token** (X-Sabi-Session) — a short-lived HS256 JWT we mint for one ElevenLabs
  conversation. The app passes it as the `secret__session_token` dynamic variable; ElevenLabs
  binds it to the tool request header and never shows it to the LLM. Tool calls therefore carry
  the user's identity without the agent (or a tampered client) being able to choose it.
"""

from __future__ import annotations

import secrets
import time
import uuid
from dataclasses import dataclass

import anyio
import firebase_admin
import jwt
from fastapi import Header, HTTPException
from firebase_admin import auth as fb_auth

from config import settings

_ISSUER = "sabi-backend"
_AUDIENCE = "sabi-tools"

if not firebase_admin._apps:  # noqa: SLF001 - idempotent init across reloads/tests
    firebase_admin.initialize_app(options={"projectId": settings.firebase_project_id})


@dataclass(frozen=True)
class User:
    uid: str
    email: str | None = None
    name: str | None = None


@dataclass(frozen=True)
class Session:
    uid: str
    chat_id: str
    jti: str
    exp: int


class AuthError(Exception):
    pass


# ---------------------------------------------------------------- Firebase ID tokens


async def verify_id_token(token: str) -> User:
    try:
        # verify_id_token is sync (and fetches Google's certs on first use); keep the loop free.
        claims = await anyio.to_thread.run_sync(fb_auth.verify_id_token, token)
    except Exception as exc:  # noqa: BLE001 - any failure is a 401
        raise AuthError(f"invalid ID token: {exc.__class__.__name__}") from exc
    return User(uid=claims["uid"], email=claims.get("email"), name=claims.get("name"))


async def current_user(authorization: str | None = Header(default=None)) -> User:
    """FastAPI dependency for app routes."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Sign in required")
    try:
        user = await verify_id_token(authorization.split(" ", 1)[1].strip())
    except AuthError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired sign-in") from exc
    import ratelimit  # noqa: PLC0415

    ok, wait = ratelimit.api_calls.allow(user.uid)
    if not ok:
        raise HTTPException(status_code=429, detail="Too many requests. Slow down small.",
                            headers={"Retry-After": str(max(1, round(wait)))})
    return user


# ---------------------------------------------------------------- session tokens


def mint_session(uid: str, chat_id: str, ttl: int | None = None) -> tuple[str, Session]:
    now = int(time.time())
    sess = Session(uid=uid, chat_id=chat_id, jti=uuid.uuid4().hex, exp=now + (ttl or settings.session_ttl_seconds))
    token = jwt.encode(
        {"sub": uid, "chat": chat_id, "jti": sess.jti, "iat": now, "exp": sess.exp, "iss": _ISSUER, "aud": _AUDIENCE},
        settings.session_signing_key,
        algorithm="HS256",
    )
    return token, sess


def verify_session(token: str | None) -> Session:
    if not token:
        raise AuthError("missing session token")
    try:
        claims = jwt.decode(
            token,
            settings.session_signing_key,
            algorithms=["HS256"],  # pinned: never accept 'none' or asymmetric confusion
            audience=_AUDIENCE,
            issuer=_ISSUER,
            options={"require": ["exp", "sub", "chat", "jti"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("session expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError(f"invalid session token: {exc.__class__.__name__}") from exc
    return Session(uid=claims["sub"], chat_id=claims["chat"], jti=claims["jti"], exp=claims["exp"])


def check_tool_secret(provided: str | None) -> bool:
    if not settings.tool_secret:
        return True
    return bool(provided) and secrets.compare_digest(provided, settings.tool_secret)


def authenticate_tool_call(secret: str | None, session_token: str | None) -> Session:
    """Both factors for agent tool calls: shared secret (it's ElevenLabs) + session (it's this user)."""
    if not check_tool_secret(secret):
        raise AuthError("invalid tool secret")
    return verify_session(session_token)
