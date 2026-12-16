"""Sabi backend: app API + ElevenLabs webhook tools + MCP server, on Firestore.

Routes
  GET   /health
  GET   /api/me                       profile (creates it on first sign-in)        [Firebase ID token]
  POST  /api/sessions                 mint a session token for one conversation   [Firebase ID token]
  PATCH /api/library/{col}/{id}       edit a Library item (reminder done, app status) [Firebase ID token]
  DELETE /api/library/{col}/{id}      delete a Library item (note, reminder, application) [Firebase ID token]
  DELETE /api/chats/{id}              delete a chat and all its messages          [Firebase ID token]
  GET   /tools                        tool catalogue (schemas)
  POST  /tools/{tool_name}            ElevenLabs server-tool webhooks             [X-Sabi-Secret + X-Sabi-Session]
  *     /mcp                          MCP streamable HTTP (same tools)             [X-Sabi-Secret + session as Bearer]

App *reads* (notes, applications, activity...) don't go through this API at all: the browser subscribes
to Firestore directly under security rules (firestore.rules), so there is no polling load here.
"""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

import tools
from auth import AuthError, User, authenticate_tool_call, current_user, mint_session
from config import settings
from mcp_server import current_session, mcp
from store import UserStore

log = logging.getLogger("sabi")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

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
    async with mcp.session_manager.run():
        yield
    await tools._http.aclose()  # noqa: SLF001


app = FastAPI(title="Sabi API", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    ref = uuid.uuid4().hex[:8]
    log.exception("unhandled error ref=%s path=%s", ref, request.url.path)
    return JSONResponse(status_code=500, content={"detail": f"Internal error (ref {ref})"})


# ---------------------------------------------------------------- app API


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
    try:
        result = await tools.run_tool(UserStore(sess.uid), tool_name, args, "webhook", {"chat_id": sess.chat_id})
        return {"ok": True, "result": result}
    except tools.ToolError as exc:
        return {"ok": False, "error": str(exc)}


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
        token = current_session.set(sess)
        try:
            await self.inner(scope, receive, send)
        finally:
            current_session.reset(token)


# Mounted last at the root so the explicit routes above win; the MCP app only answers /mcp.
app.mount("/", _MCPAuth(mcp_app))
