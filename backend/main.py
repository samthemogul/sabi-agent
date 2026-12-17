"""Sabi backend: app API + ElevenLabs webhook tools + MCP server, on Firestore.

Routes
  GET   /health
  GET   /api/me                       profile (creates it on first sign-in)        [Firebase ID token]
  POST  /api/sessions                 mint a session token for one conversation   [Firebase ID token]
  PATCH /api/library/{col}/{id}       edit a Library item (reminder done, app status) [Firebase ID token]
  DELETE /api/library/{col}/{id}      delete a Library item (note, reminder, application) [Firebase ID token]
  DELETE /api/chats/{id}              delete a chat and all its messages          [Firebase ID token]
  GET   /api/connectors               status of every connector (Google, email, SMS, research) [Firebase ID token]
  POST  /api/research/{id}/cancel     stop a running research job                  [Firebase ID token]
  POST  /api/chats/{id}/title         name a chat from its first messages (Claude) [Firebase ID token]
  GET   /api/push/config              VAPID public key for the browser             [Firebase ID token]
  POST  /api/push/subscribe           save a device for reminder notifications     [Firebase ID token]
  POST  /api/push/unsubscribe         forget a device                              [Firebase ID token]
  POST  /api/push/test                send a test notification                     [Firebase ID token]
  GET   /api/integrations/google      connection status                           [Firebase ID token]
  POST  /api/integrations/google/connect   → Google consent URL (state-signed)    [Firebase ID token]
  GET   /api/integrations/google/callback  OAuth redirect target (state-verified)
  DELETE /api/integrations/google     revoke + forget                             [Firebase ID token]
  GET   /tools                        tool catalogue (schemas)
  POST  /tools/{tool_name}            ElevenLabs server-tool webhooks             [X-Sabi-Secret + X-Sabi-Session]
  *     /mcp                          MCP streamable HTTP (same tools)             [X-Sabi-Secret + session as Bearer]

App *reads* (notes, applications, activity...) don't go through this API at all: the browser subscribes
to Firestore directly under security rules (firestore.rules), so there is no polling load here.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

import google_workspace as gw
import observability
import push
import ratelimit
import research
import tools
from auth import AuthError, User, authenticate_tool_call, current_user, mint_session
from config import settings
from mcp_server import current_session, mcp
from google.cloud.firestore_v1 import async_transactional as firestore_transactional

from store import UserStore

observability.setup_logging()
observability.setup_sentry()
log = logging.getLogger("sabi")

mcp_app = mcp.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
    # Public server behind a platform proxy, so Host-header pinning is off; auth is secret + session.
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    log.info("Sabi API starting (project=%s, emulators=%s)", settings.firebase_project_id, settings.using_emulators)
    scheduler = asyncio.create_task(push.scheduler_loop()) if push.configured() and settings.push_scheduler else None
    async with mcp.session_manager.run():
        yield
    if scheduler:
        scheduler.cancel()
    await research.cancel_all()
    await tools._http.aclose()  # noqa: SLF001
    await gw._http.aclose()  # noqa: SLF001


app = FastAPI(title="Sabi API", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"],
                   expose_headers=["X-Request-ID", "Retry-After"])
app.add_middleware(observability.RequestContext)  # outermost: ids and timing cover everything


def client_ip(request: Request) -> str:
    # Behind Render's proxy the real client is the first X-Forwarded-For hop.
    if settings.trust_proxy and (xff := request.headers.get("x-forwarded-for")):
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.middleware("http")
async def ip_rate_limit(request: Request, call_next):
    # Browser-facing /api only: /tools and /mcp come from ElevenLabs' few shared IPs.
    if request.url.path.startswith("/api/") and request.method != "OPTIONS":
        ok, wait = ratelimit.api_ips.allow(client_ip(request))
        if not ok:
            return JSONResponse({"detail": "Too many requests from this network. Try again shortly."}, status_code=429,
                                headers={"Retry-After": str(max(1, round(wait)))})
    return await call_next(request)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    ref = observability.request_id.get()  # same id as the X-Request-ID header and the logs
    log.exception("unhandled error ref=%s path=%s", ref, request.url.path)
    return JSONResponse(status_code=500, content={"detail": f"Internal error (ref {ref})"})


# ---------------------------------------------------------------- app API


@app.get("/metrics", include_in_schema=False)
async def metrics(authorization: str | None = Header(default=None)):
    from fastapi.responses import PlainTextResponse

    if settings.metrics_token:
        if authorization != f"Bearer {settings.metrics_token}":
            raise HTTPException(status_code=401, detail="Unauthorized")
    elif not settings.using_emulators:
        raise HTTPException(status_code=404, detail="Not found")  # never public in production
    return PlainTextResponse(observability.metrics.render(), media_type="text/plain; version=0.0.4")


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "email_configured": bool(settings.resend_api_key or settings.smtp_host),
            "emulators": settings.using_emulators}


@app.get("/api/me")
async def me(user: User = Depends(current_user)) -> dict[str, Any]:
    profile = await UserStore(user.uid).ensure_profile(user.email, user.name)
    return {"uid": user.uid, "email": user.email, "displayName": profile.get("displayName") or user.name,
            "preferredLanguage": profile.get("preferredLanguage", "auto")}


class SessionRequest(BaseModel):
    chat_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


@app.post("/api/sessions")
async def create_session(body: SessionRequest, user: User = Depends(current_user)) -> dict[str, Any]:
    """Token for one ElevenLabs conversation; the app passes it as `secret__session_token`."""
    token, sess = mint_session(user.uid, body.chat_id)
    return {"session_token": token, "expires_at": sess.exp}


LIBRARY_DELETABLE = {"notes", "applications"}


def _check_library(collection: str, item_id: str, deletable: bool = False) -> None:
    allowed = LIBRARY_DELETABLE if deletable else set(tools.LIBRARY_EDITS)
    if collection not in allowed:
        raise HTTPException(status_code=404, detail="Not found")
    if not item_id.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail="Invalid id")


@app.patch("/api/library/{collection}/{item_id}")
async def edit_library(collection: str, item_id: str, changes: dict[str, Any] = Body(...),
                       user: User = Depends(current_user)) -> dict[str, Any]:
    _check_library(collection, item_id)
    store = UserStore(user.uid)
    entry = {"tool": f"edit_{collection[:-1]}", "source": "app", "inputSummary": tools._summarise({"id": item_id, **changes})}  # noqa: SLF001
    try:
        item = await tools.edit_library_item(store, collection, item_id, changes)
    except tools.ToolError as exc:
        await store.log_activity({**entry, "success": False, "error": str(exc)})
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await store.log_activity({**entry, "success": True})
    return item


@app.delete("/api/library/{collection}/{item_id}")
async def delete_library(collection: str, item_id: str, user: User = Depends(current_user)) -> dict[str, Any]:
    _check_library(collection, item_id, deletable=True)
    store = UserStore(user.uid)
    await store.col(collection).document(item_id).delete()
    if collection == "notes":
        await push.cancel_reminder(user.uid, item_id)
    await store.log_activity({"tool": f"delete_{collection[:-1]}", "source": "app",
                              "inputSummary": tools._summarise({"id": item_id}), "success": True})  # noqa: SLF001
    return {"ok": True}


@app.delete("/api/chats/{chat_id}")
async def delete_chat(chat_id: str, user: User = Depends(current_user)) -> dict[str, Any]:
    """Recursive delete (chat + messages). Clients can't delete directly: rules forbid it, so a chat
    is never left half-deleted with orphaned messages. Notes/applications made in the chat are
    Library items and are kept."""
    if not chat_id.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail="Invalid chat id")
    deleted = await UserStore(user.uid).delete_chat(chat_id)
    return {"ok": True, "deleted_messages": deleted}


# ---------------------------------------------------------------- web push


class PushSubscription(BaseModel):
    endpoint: str = Field(max_length=2000)
    keys: dict[str, str]


@app.get("/api/push/config")
async def push_config(user: User = Depends(current_user)) -> dict[str, Any]:
    return {"available": push.configured(), "public_key": settings.vapid_public_key or None}


@app.post("/api/push/subscribe")
async def push_subscribe(body: PushSubscription, request: Request, user: User = Depends(current_user)) -> dict[str, Any]:
    if not push.configured():
        raise HTTPException(status_code=503, detail="Push isn't set up on the server (VAPID keys)")
    try:
        return await push.subscribe(user.uid, body.model_dump(), request.headers.get("user-agent"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/push/unsubscribe")
async def push_unsubscribe(body: PushSubscription, user: User = Depends(current_user)) -> dict[str, Any]:
    await push.unsubscribe(user.uid, body.endpoint)
    return {"ok": True}


@app.post("/api/push/test")
async def push_test(user: User = Depends(current_user)) -> dict[str, Any]:
    sent = await push.send_to_user(user.uid, "Sabi", "Notifications dey work. I go remind you when e reach time.", url="/connectors")
    return {"sent": sent}


def _check_id(value: str, what: str) -> None:
    if not value or len(value) > 128 or not value.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail=f"Invalid {what} id")


@app.post("/api/research/{job_id}/cancel")
async def cancel_research(job_id: str, user: User = Depends(current_user)) -> dict[str, Any]:
    _check_id(job_id, "research")
    try:
        return await research.request_cancel(UserStore(user.uid), job_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/chats/{chat_id}/title")
async def title_chat(chat_id: str, user: User = Depends(current_user)) -> dict[str, Any]:
    """Give a chat a short title from what it's about (one small Claude call). Runs at most once
    per chat, and never overrides a title the user typed."""
    _check_id(chat_id, "chat")
    if not research.available():
        raise HTTPException(status_code=503, detail="Titles need ANTHROPIC_API_KEY")
    s = UserStore(user.uid)
    chat_ref = s.col("chats").document(chat_id)
    snap = await chat_ref.get()
    if not snap.exists:
        raise HTTPException(status_code=404, detail="Chat not found")
    chat = snap.to_dict() or {}
    if chat.get("titleSource") in ("user", "agent"):
        return {"title": chat.get("title"), "titleSource": chat.get("titleSource"), "skipped": True}
    q = chat_ref.collection("messages").order_by("createdAt").limit(8)
    lines = []
    async for m in q.stream():
        d = m.to_dict() or {}
        if d.get("kind") == "text" and d.get("text"):
            lines.append(f"{'User' if d.get('role') == 'user' else 'Sabi'}: {str(d['text'])[:600]}")
    if not any(line.startswith("User:") for line in lines):
        raise HTTPException(status_code=409, detail="Nothing to title yet")
    try:
        title = await research.generate_title("\n".join(lines))
    except Exception as exc:  # noqa: BLE001
        log.warning("title generation failed: %s", exc)
        raise HTTPException(status_code=502, detail="Couldn't generate a title") from exc
    if not title:
        raise HTTPException(status_code=502, detail="Couldn't generate a title")

    @firestore_transactional
    async def apply(tx):
        cur = (await chat_ref.get(transaction=tx)).to_dict() or {}
        if cur.get("titleSource") == "user":  # renamed while we were thinking
            return cur.get("title"), "user"
        tx.update(chat_ref, {"title": title, "titleSource": "agent"})
        return title, "agent"

    final, source = await apply(s.db.transaction())
    return {"title": final, "titleSource": source}


# ---------------------------------------------------------------- Google Workspace


class ConnectRequest(BaseModel):
    calendar: bool = False
    drive: bool = False  # full Drive: find, read and edit the user's own files
    return_to: str = Field(default="/library", max_length=300)


@app.get("/api/connectors")
async def connectors(user: User = Depends(current_user)) -> dict[str, Any]:
    """Everything Sabi can be connected to, and the state of each, for the Connectors page."""
    sms_ready = (settings.sms_provider == "termii" and bool(settings.termii_api_key and settings.termii_sender_id)) or (
        settings.sms_provider == "twilio" and bool(settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from))
    return {
        "google": await gw.status(user.uid),
        "email": {"available": bool(settings.resend_api_key or settings.smtp_host),
                  "provider": "resend" if settings.resend_api_key else ("smtp" if settings.smtp_host else None)},
        "sms": {"available": sms_ready, "provider": settings.sms_provider or None, "daily_limit": settings.sms_daily_limit},
        "research": {"available": research.available(), "daily_limit": settings.research_daily_limit},
    }


@app.get("/api/integrations/google")
async def google_status(user: User = Depends(current_user)) -> dict[str, Any]:
    return await gw.status(user.uid)


@app.post("/api/integrations/google/connect")
async def google_connect(body: ConnectRequest, user: User = Depends(current_user)) -> dict[str, Any]:
    """Returns Google's consent URL; the app navigates there. The signed `state` binds the
    callback to this user, so a stolen or replayed callback can't attach Google to someone else."""
    current = await gw.status(user.uid)
    try:
        return {"auth_url": gw.auth_url(user.uid, calendar=body.calendar or current["calendar"],
                                        drive=body.drive or current["drive"],
                                        return_to=body.return_to, already=current["scopes"])}
    except gw.GoogleError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/integrations/google/callback", include_in_schema=False)
async def google_callback(state: str = "", code: str | None = None, error: str | None = None) -> RedirectResponse:
    def back(path: str, outcome: str) -> RedirectResponse:
        sep = "&" if "?" in path else "?"
        return RedirectResponse(f"{settings.frontend_url}{path}{sep}google={outcome}", status_code=303)

    try:
        uid, return_to = gw.verify_state(state)
    except gw.GoogleError:
        return back("/library", "expired")
    if error or not code:  # user pressed Cancel on Google's screen
        return back(return_to, "cancelled")
    try:
        await gw.exchange_code(uid, code)
    except gw.GoogleError as exc:
        log.warning("google connect failed uid=%s: %s", uid[:6], exc)
        return back(return_to, "error")
    await UserStore(uid).log_activity({"tool": "connect_google", "source": "app", "inputSummary": "{}", "success": True})
    return back(return_to, "connected")


@app.delete("/api/integrations/google")
async def google_disconnect(user: User = Depends(current_user)) -> dict[str, Any]:
    await gw.disconnect(user.uid)
    await UserStore(user.uid).log_activity({"tool": "disconnect_google", "source": "app", "inputSummary": "{}", "success": True})
    return {"ok": True}


# ---------------------------------------------------------------- agent tools (webhooks)


@app.get("/tools")
async def list_tools() -> list[dict[str, Any]]:
    return [{"name": n, "description": d, "input_schema": m.model_json_schema()} for n, (m, _, d) in tools.TOOLS.items()]


@app.post("/tools/{tool_name}")
async def call_tool(
    tool_name: str,
    args: dict[str, Any] | None = Body(default=None),
    x_sabi_secret: str | None = Header(default=None),
    x_sabi_session: str | None = Header(default=None),
) -> dict[str, Any]:
    """ElevenLabs server-tool webhook.

    Auth failures are 401s (nothing logged to a user we can't identify). Tool failures are 200 with
    ok=false so the agent can read the reason out loud instead of getting an opaque HTTP error.
    """
    try:
        sess = authenticate_tool_call(x_sabi_secret, x_sabi_session)
    except AuthError as exc:
        log.warning("tool auth rejected tool=%s reason=%s", tool_name, exc)
        raise HTTPException(status_code=401, detail="Unauthorized tool call") from exc
    allowed, _ = ratelimit.tool_calls.allow(sess.uid)
    if not allowed:  # a looping agent or a leaked session: tell the agent in words, don't run the tool
        log.warning("tool rate limit uid=%s… tool=%s", sess.uid[:6], tool_name)
        return {"ok": False, "error": "Too many actions in a short time. Wait a moment, then try again."}
    try:
        result = await tools.run_tool(UserStore(sess.uid), tool_name, args, "webhook", {"chat_id": sess.chat_id})
        return {"ok": True, "result": result}
    except tools.ToolError as exc:
        body: dict[str, Any] = {"ok": False, "error": str(exc)}
        if exc.needs:  # lets the app show e.g. a "Connect Google" button on the card
            body["needs"] = exc.needs
        return body


# ---------------------------------------------------------------- MCP


class _MCPAuth:
    """Secret + session check in front of the MCP app; puts the session in a contextvar for the tools."""

    def __init__(self, inner: ASGIApp) -> None:
        self.inner = inner

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.inner(scope, receive, send)
            return
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        bearer = headers.get("authorization", "")
        session_token = headers.get("x-sabi-session") or (bearer[7:].strip() if bearer.lower().startswith("bearer ") else None)
        try:
            sess = authenticate_tool_call(headers.get("x-sabi-secret"), session_token)
        except AuthError:
            await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": b'{"error":"unauthorized"}'})
            return
        if not ratelimit.tool_calls.allow(sess.uid)[0]:
            await send({"type": "http.response.start", "status": 429, "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": b'{"error":"rate limited"}'})
            return
        token = current_session.set(sess)
        try:
            await self.inner(scope, receive, send)
        finally:
            current_session.reset(token)


# Mounted last at the root so the explicit routes above win; the MCP app only answers /mcp.
app.mount("/", _MCPAuth(mcp_app))
