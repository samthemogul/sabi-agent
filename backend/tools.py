"""Sabi tool implementations.

One async function per tool, each operating on a UserStore (one user's data). Sabi does not place
orders or buy anything: it saves notes/reminders, tracks applications, sends email (and, from
Phase 4, researches products and links out to the store). MCP, the ElevenLabs
webhooks and the REST API all go through `run_tool`, so validation, error messages and activity
logging are identical on every transport.
"""

from __future__ import annotations

import json
import smtplib
import time
from email.message import EmailMessage
from typing import Any, Awaitable, Callable

import anyio
import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

from config import settings
from store import UserStore, to_json

# One shared HTTP client per process: connection reuse to the email provider.
_http = httpx.AsyncClient(timeout=15)


class ToolError(Exception):
    """A failure we want to report back to the agent verbatim."""


# --------------------------------------------------------------------------
# Input schemas (shared by MCP, webhooks and REST)
# --------------------------------------------------------------------------


class SaveNoteInput(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    remind_at: str | None = Field(default=None, description="ISO 8601 datetime for the reminder, if any")


class ListInput(BaseModel):
    limit: int | None = Field(default=10, ge=1, le=50)


class TrackApplicationInput(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    role: str = Field(default="Not specified", max_length=120)
    status: str = Field(default="Applied", max_length=40)

    @field_validator("role", mode="before")
    @classmethod
    def _blank_role(cls, v: Any) -> Any:
        return v or "Not specified"


class UpdateApplicationInput(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    status: str = Field(min_length=1, max_length=40)


class SendEmailInput(BaseModel):
    to: str = Field(max_length=254)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)

    @field_validator("to")
    @classmethod
    def _looks_like_email(cls, v: str) -> str:
        v = v.strip()
        if "@" not in v or "." not in v.split("@")[-1] or " " in v:
            raise ValueError(f"'{v}' is not a valid email address")
        return v


# --------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------


async def save_note(s: UserStore, a: SaveNoteInput, ctx: dict[str, Any]) -> dict[str, Any]:
    note = await s.add("notes", {"text": a.text, "remindAt": a.remind_at, "done": False, "chatId": ctx.get("chat_id")})
    return {"note_id": note["id"], "text": a.text, "remind_at": a.remind_at}


async def list_notes(s: UserStore, a: ListInput, ctx: dict[str, Any]) -> dict[str, Any]:
    rows, more = await s.list("notes", limit=a.limit)
    notes = [{"note_id": n["id"], "text": n["text"], "remind_at": n.get("remindAt")} for n in rows]
    return {"notes": notes, "count": len(notes), "has_more": bool(more)}


async def track_application(s: UserStore, a: TrackApplicationInput, ctx: dict[str, Any]) -> dict[str, Any]:
    app = await s.add("applications", {"company": a.company, "companyKey": a.company.strip().lower(),
                                       "role": a.role, "status": a.status})
    return {"application_id": app["id"], "company": a.company, "role": a.role, "status": a.status}


async def update_application_status(s: UserStore, a: UpdateApplicationInput, ctx: dict[str, Any]) -> dict[str, Any]:
    app = await s.latest_application_for(a.company)
    if app is None:
        raise ToolError(f"No application found for company '{a.company}'")
    updated = await s.update("applications", app["id"], {"status": a.status})
    return {"application": {"application_id": updated["id"], "company": updated["company"],
                            "role": updated["role"], "status": updated["status"]}}


async def _send_via_resend(a: SendEmailInput) -> str:
    resp = await _http.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {settings.resend_api_key}"},
        json={"from": settings.email_from, "to": [a.to], "subject": a.subject, "text": a.body},
    )
    if resp.status_code >= 400:
        raise ToolError(f"Email provider rejected the message ({resp.status_code}): {resp.text[:200]}")
    return resp.json().get("id", "")


def _send_via_smtp_sync(a: SendEmailInput) -> str:
    import os

    msg = EmailMessage()
    msg["From"] = os.getenv("EMAIL_FROM") or os.environ["SMTP_USER"]
    msg["To"] = a.to
    msg["Subject"] = a.subject
    msg.set_content(a.body)
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=15) as smtp:
        smtp.starttls()
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        smtp.send_message(msg)
    return msg.get("Message-ID", "") or "smtp-sent"


async def send_email(s: UserStore, a: SendEmailInput, ctx: dict[str, Any]) -> dict[str, Any]:
    if settings.resend_api_key:
        message_id, provider = await _send_via_resend(a), "resend"
    elif settings.smtp_host:
        message_id, provider = await anyio.to_thread.run_sync(_send_via_smtp_sync, a), "smtp"
    else:
        raise ToolError("Email is not configured on the server (set RESEND_API_KEY or SMTP_*)")
    await s.add("emails", {"to": a.to, "subject": a.subject, "providerMessageId": message_id, "chatId": ctx.get("chat_id")})
    return {"sent": True, "to": a.to, "subject": a.subject, "message_id": message_id, "provider": provider}


async def get_activity_log(s: UserStore, a: ListInput, ctx: dict[str, Any]) -> dict[str, Any]:
    rows, _ = await s.list("activity", limit=a.limit)
    return {"activity": [{k: to_json(r.get(k)) for k in ("tool", "success", "error", "createdAt")} for r in rows]}


ToolFn = Callable[[UserStore, Any, dict[str, Any]], Awaitable[dict[str, Any]]]

# Registry: name -> (input model, implementation, description)
TOOLS: dict[str, tuple[type[BaseModel], ToolFn, str]] = {
    "save_note": (SaveNoteInput, save_note, "Save a note or reminder. remind_at is an ISO 8601 datetime."),
    "list_notes": (ListInput, list_notes, "List the user's most recent notes and reminders."),
    "track_application": (TrackApplicationInput, track_application,
                          "Start tracking a job application (default status 'Applied')."),
    "update_application_status": (UpdateApplicationInput, update_application_status,
                                  "Update the status of a tracked job application by company name."),
    "send_email": (SendEmailInput, send_email,
                   "Send an email. Only call after the user has confirmed recipient, subject and body."),
    "get_activity_log": (ListInput, get_activity_log, "Recent tool calls with timestamps."),
}

# List-style results are large and only useful live; store just their size in the activity log.
_SUMMARISE_IN_LOG = {"list_notes", "get_activity_log"}


# --------------------------------------------------------------------------
# Execution + activity logging
# --------------------------------------------------------------------------


def _summarise(args: dict[str, Any]) -> str:
    text = json.dumps(args, ensure_ascii=False, default=str)
    return text if len(text) <= 400 else text[:397] + "..."


def _friendly_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'input'}: {e['msg']}" for e in exc.errors())
    return str(exc) or exc.__class__.__name__


async def run_tool(store: UserStore, name: str, raw_args: dict[str, Any] | None, source: str,
                   ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate, execute and log one tool call for one user. Raises ToolError on failure."""
    raw_args = raw_args or {}
    ctx = ctx or {}
    spec = TOOLS.get(name)
    started = time.perf_counter()
    entry = {"tool": name, "source": source, "inputSummary": _summarise(raw_args), "chatId": ctx.get("chat_id")}

    try:
        if spec is None:
            raise ToolError(f"Unknown tool: {name}")
        model, fn, _ = spec
        result = await fn(store, model.model_validate(raw_args), ctx)
    except Exception as exc:  # noqa: BLE001 - every failure must be logged and surfaced
        msg = _friendly_error(exc)
        await store.log_activity({**entry, "success": False, "error": msg,
                                  "durationMs": round((time.perf_counter() - started) * 1000, 2)})
        raise ToolError(msg) from exc

    result = to_json(result)
    stored = {"count": result.get("count")} if name in _SUMMARISE_IN_LOG else result
    await store.log_activity({**entry, "success": True, "result": stored,
                              "durationMs": round((time.perf_counter() - started) * 1000, 2)})
    return result


# --------------------------------------------------------------------------
# Library management from the app (not agent tools)
# --------------------------------------------------------------------------

# What the app may change on each Library collection. Everything else is agent-tool-only.
LIBRARY_EDITS: dict[str, dict[str, type]] = {
    "notes": {"done": bool},
    "applications": {"status": str},
}


async def edit_library_item(store: UserStore, collection: str, item_id: str, changes: dict[str, Any]) -> dict[str, Any]:
    allowed = LIBRARY_EDITS.get(collection)
    if allowed is None:
        raise ToolError(f"Can't edit {collection}")
    clean: dict[str, Any] = {}
    for k, v in changes.items():
        if k not in allowed or not isinstance(v, allowed[k]):
            raise ToolError(f"Can't set {k} on {collection}")
        if isinstance(v, str):
            v = v.strip()[:40]
            if not v:
                raise ToolError(f"{k} can't be empty")
        clean[k] = v
    if not clean:
        raise ToolError("Nothing to change")
    try:
        return to_json(await store.update(collection, item_id, clean))
    except LookupError as exc:
        raise ToolError(str(exc)) from exc
