"""Agent tools for Google Workspace and the end-of-day digest.

The agent writes the content; these tools build the file, upload it to the user's Drive (converted
to a native Google file), record it in the Library (users/{uid}/docs) and return a link.
"""

from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter
from pydantic import BaseModel, Field, field_validator

import builders
import google_workspace as gw
from errors import ToolError
from store import UserStore, to_json

DEFAULT_TZ = "Africa/Lagos"


class CreateDocInput(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    content_markdown: str = Field(min_length=1, max_length=60_000, description="The full document in Markdown")


class CreateSheetInput(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    columns: list[str] = Field(min_length=1, max_length=26)
    rows: list[list[Any]] = Field(default_factory=list, max_length=2000)


class Slide(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    bullets: list[str] = Field(default_factory=list, max_length=10)
    notes: str | None = Field(default=None, max_length=3000)


class CreateSlidesInput(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    subtitle: str | None = Field(default=None, max_length=200)
    slides: list[Slide] = Field(min_length=1, max_length=30)


class CreateEventInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    start: str = Field(description="ISO 8601 start, e.g. 2026-12-18T15:00:00+01:00")
    end: str | None = Field(default=None, description="ISO 8601 end; defaults to 1 hour after start")
    description: str | None = Field(default=None, max_length=4000)
    reminder_minutes: int | None = Field(default=30, ge=0, le=40320)

    @field_validator("start", "end")
    @classmethod
    def _iso(cls, v: str | None) -> str | None:
        if v is None:
            return v
        try:
            datetime.fromisoformat(v)
        except ValueError as exc:
            raise ValueError(f"'{v}' is not an ISO 8601 date-time") from exc
        return v


class DigestInput(BaseModel):
    date: str | None = Field(default=None, description="YYYY-MM-DD in the user's timezone; default today")
    save_as_doc: bool = False
    email_to: str | None = None


# ---------------------------------------------------------------- helpers


async def _token(uid: str, scope: str = gw.SCOPE_DRIVE_FILE) -> str:
    try:
        return await gw.access_token(uid, scope)
    except gw.GoogleError as exc:
        raise ToolError(str(exc), needs=exc.needs) from exc


async def _record(s: UserStore, kind: str, f: gw.DriveFile, title: str, summary: str, ctx: dict[str, Any]) -> dict[str, Any]:
    await s.add("docs", {"kind": kind, "title": title, "url": f.url, "driveFileId": f.id,
                         "summary": summary[:300], "chatId": ctx.get("chat_id")})
    return {"kind": kind, "title": title, "url": f.url, "file_id": f.id}


def _first_text(markdown: str) -> str:
    for line in markdown.splitlines():
        t = line.strip().lstrip("#>-*0123456789. ").strip()
        if t:
            return t
    return ""


async def _upload(uid: str, *, kind: str, name: str, content: bytes, mime: str) -> gw.DriveFile:
    token = await _token(uid)
    try:
        return await gw.upload_converted(token, name=name, kind=kind, content=content, source_mime=mime)
    except gw.GoogleError as exc:
        raise ToolError(str(exc), needs=exc.needs) from exc


# ---------------------------------------------------------------- the user's own Drive files


class SearchDriveInput(BaseModel):
    query: str = Field(min_length=1, max_length=200, description="Words from the file name or content, e.g. 'CV', 'sales December'")
    limit: int = Field(default=8, ge=1, le=20)


class ReadFileInput(BaseModel):
    file_id: str = Field(min_length=5, max_length=200, pattern=r"^[A-Za-z0-9_-]+$")


class EditDocInput(BaseModel):
    file_id: str = Field(min_length=5, max_length=200, pattern=r"^[A-Za-z0-9_-]+$")
    mode: str = Field(pattern="^(append|replace|rewrite)$", description="append text at the end, replace exact wording, or rewrite the whole doc")
    text: str = Field(min_length=1, max_length=60_000, description="append: the text to add. replace: the new wording. rewrite: the full new document in Markdown")
    find: str | None = Field(default=None, max_length=2000, description="replace only: the exact existing wording to change")


class EditSheetInput(BaseModel):
    file_id: str = Field(min_length=5, max_length=200, pattern=r"^[A-Za-z0-9_-]+$")
    mode: str = Field(pattern="^(append_rows|update_range)$")
    rows: list[list[Any]] = Field(min_length=1, max_length=1000)
    tab: str | None = Field(default=None, max_length=100, description="Sheet tab name (append_rows); default the first tab")
    range: str | None = Field(default=None, max_length=60, pattern=r"^[^;]{1,60}$", description="update_range only: A1 range, e.g. 'Sheet1!B2:C3'")


async def _drive_token(uid: str) -> str:
    return await _token(uid, gw.SCOPE_DRIVE)


async def _call(coro):
    try:
        return await coro
    except gw.GoogleError as exc:
        raise ToolError(str(exc), needs=exc.needs) from exc


async def search_drive(s: UserStore, a: SearchDriveInput, ctx: dict[str, Any]) -> dict[str, Any]:
    files = await _call(gw.search_files(await _drive_token(s.uid), a.query, a.limit))
    return {"query": a.query, "count": len(files), "files": files}


async def read_drive_file(s: UserStore, a: ReadFileInput, ctx: dict[str, Any]) -> dict[str, Any]:
    token = await _drive_token(s.uid)
    meta = await _call(gw.file_meta(token, a.file_id))
    text = await _call(gw.read_text(token, meta, max_chars=24_000))
    return {"file_id": a.file_id, "name": meta.get("name"), "kind": gw.READABLE.get(meta.get("mimeType"), "other"),
            "url": meta.get("webViewLink"), "can_edit": bool((meta.get("capabilities") or {}).get("canEdit")),
            "chars": len(text), "content": text}


async def _editable(token: str, file_id: str, want: str) -> dict[str, Any]:
    meta = await _call(gw.file_meta(token, file_id))
    kind = gw.READABLE.get(meta.get("mimeType"))
    if kind != want:
        raise ToolError(f"That file is a {kind or 'different type'}, not a Google {'Doc' if want == 'doc' else 'Sheet'}.")
    if not (meta.get("capabilities") or {}).get("canEdit"):
        raise ToolError("You only have view access to that file, so I can't change it.")
    return meta


async def edit_doc(s: UserStore, a: EditDocInput, ctx: dict[str, Any]) -> dict[str, Any]:
    token = await _drive_token(s.uid)
    meta = await _editable(token, a.file_id, "doc")
    changed = None
    if a.mode == "append":
        await _call(gw.doc_append(token, a.file_id, a.text))
    elif a.mode == "replace":
        if not a.find:
            raise ToolError("Tell me the exact wording to replace.")
        changed = await _call(gw.doc_replace(token, a.file_id, a.find, a.text))
        if changed == 0:
            raise ToolError("I couldn't find that exact wording in the document, so nothing changed.")
    else:
        await _call(gw.doc_rewrite(token, a.file_id, builders.doc_html(meta.get("name") or "Document", a.text)))
    return {"kind": "doc", "title": meta.get("name"), "url": meta.get("webViewLink"), "file_id": a.file_id,
            "mode": a.mode, "occurrences": changed, "undo": "File → Version history in Google Docs"}


async def edit_sheet(s: UserStore, a: EditSheetInput, ctx: dict[str, Any]) -> dict[str, Any]:
    token = await _drive_token(s.uid)
    meta = await _editable(token, a.file_id, "sheet")
    if a.mode == "append_rows":
        n = await _call(gw.sheet_append(token, a.file_id, a.tab, a.rows))
        detail = {"rows_added": n}
    else:
        if not a.range:
            raise ToolError("Tell me which cells to update (an A1 range like Sheet1!B2:C3).")
        detail = {"cells_updated": await _call(gw.sheet_update(token, a.file_id, a.range, a.rows))}
    return {"kind": "sheet", "title": meta.get("name"), "url": meta.get("webViewLink"), "file_id": a.file_id,
            "mode": a.mode, **detail, "undo": "File → Version history in Google Sheets"}


# ---------------------------------------------------------------- tools


async def create_doc(s: UserStore, a: CreateDocInput, ctx: dict[str, Any]) -> dict[str, Any]:
    f = await _upload(s.uid, kind="doc", name=a.title, content=builders.doc_html(a.title, a.content_markdown), mime="text/html")
    return await _record(s, "doc", f, a.title, _first_text(a.content_markdown), ctx)


async def create_sheet(s: UserStore, a: CreateSheetInput, ctx: dict[str, Any]) -> dict[str, Any]:
    f = await _upload(s.uid, kind="sheet", name=a.title, content=builders.sheet_csv(a.columns, a.rows), mime="text/csv")
    try:
        await gw.style_sheet_header(await _token(s.uid), f.id, len(a.columns))
    except Exception:  # noqa: BLE001 - styling is cosmetic; the sheet already exists
        pass
    out = await _record(s, "sheet", f, a.title, f"{len(a.rows)} rows · {', '.join(a.columns[:4])}", ctx)
    return {**out, "rows": len(a.rows), "columns": a.columns}


async def create_slides(s: UserStore, a: CreateSlidesInput, ctx: dict[str, Any]) -> dict[str, Any]:
    pptx = builders.slides_pptx(a.title, [sl.model_dump() for sl in a.slides], a.subtitle)
    f = await _upload(s.uid, kind="slides", name=a.title, content=pptx,
                      mime="application/vnd.openxmlformats-officedocument.presentationml.presentation")
    out = await _record(s, "slides", f, a.title, f"{len(a.slides) + 1} slides · " + ", ".join(sl.title for sl in a.slides[:3]), ctx)
    return {**out, "slides": len(a.slides) + 1}


async def create_calendar_event(s: UserStore, a: CreateEventInput, ctx: dict[str, Any]) -> dict[str, Any]:
    token = await _token(s.uid, gw.SCOPE_CALENDAR)
    start = datetime.fromisoformat(a.start)
    end = datetime.fromisoformat(a.end) if a.end else start + timedelta(hours=1)
    if end <= start:
        raise ToolError("The event has to end after it starts.")
    try:
        ev = await gw.create_event(token, title=a.title, start=start.isoformat(), end=end.isoformat(),
                                   description=a.description, reminder_minutes=a.reminder_minutes, tz=DEFAULT_TZ)
    except gw.GoogleError as exc:
        raise ToolError(str(exc), needs=exc.needs) from exc
    return {"event_id": ev["id"], "url": ev["url"], "title": a.title, "start": start.isoformat(), "end": end.isoformat()}


# ---------------------------------------------------------------- end-of-day digest


def _day_bounds(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    start = datetime.combine(day, dtime.min, tz)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)


def _parse_iso(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(v)
        return d if d.tzinfo else d.replace(tzinfo=ZoneInfo(DEFAULT_TZ))
    except ValueError:
        return None


async def end_of_day_report(s: UserStore, a: DigestInput, ctx: dict[str, Any]) -> dict[str, Any]:
    tz = ZoneInfo(DEFAULT_TZ)
    try:
        day = date.fromisoformat(a.date) if a.date else datetime.now(tz).date()
    except ValueError as exc:
        raise ToolError(f"'{a.date}' is not a date (YYYY-MM-DD)") from exc
    start, end = _day_bounds(day, tz)
    tomorrow_end = end + timedelta(days=1)

    # Everything Sabi did today (bounded), straight from the audit log.
    q = (s.col("activity").where(filter=FieldFilter("createdAt", ">=", start))
         .where(filter=FieldFilter("createdAt", "<", end))
         .order_by("createdAt", direction=firestore.Query.ASCENDING).limit(500))
    acts = [d.to_dict() async for d in q.stream()]
    ok = [x for x in acts if x.get("success") and x.get("source") != "app"]

    # Reminders around today: bounded scan of recent notes, filtered on the parsed time
    # (remindAt is stored as the ISO string the agent gave, possibly with different offsets).
    recent_notes, _ = await s.list("notes", limit=300)
    due_today, due_tomorrow = [], []
    for n in recent_notes:
        at = _parse_iso(n.get("remindAt"))
        if not at:
            continue
        item = {"text": n["text"], "time": at.astimezone(tz).strftime("%H:%M"), "done": bool(n.get("done"))}
        if start <= at < end:
            due_today.append(item)
        elif end <= at < tomorrow_end:
            due_tomorrow.append(item)
    notes_today = [n["text"] for n in recent_notes
                   if not n.get("remindAt") and isinstance(n.get("createdAt"), datetime) and start <= n["createdAt"] < end]

    def results(*tools: str) -> list[dict[str, Any]]:
        return [x.get("result") or {} for x in ok if x.get("tool") in tools]

    applications = [
        {"company": r.get("company") or (r.get("application") or {}).get("company"),
         "status": r.get("status") or (r.get("application") or {}).get("status")}
        for r in results("track_application", "update_application_status")
    ]
    emails = [{"to": r.get("to"), "subject": r.get("subject")} for r in results("send_email")]
    texts = [{"to": r.get("to"), "message": (r.get("message") or "")[:80]} for r in results("send_sms")]
    files = [{"kind": r.get("kind"), "title": r.get("title"), "url": r.get("url")} for r in results("create_doc", "create_sheet", "create_slides")]
    events = [{"title": r.get("title"), "start": r.get("start")} for r in results("create_calendar_event")]
    failed = [{"tool": x.get("tool"), "error": x.get("error")} for x in acts if not x.get("success")]
    open_items = [r for r in due_today if not r["done"]]

    digest = {
        "date": day.isoformat(),
        "weekday": day.strftime("%A"),
        "reminders_today": due_today,
        "reminders_tomorrow": due_tomorrow,
        "notes_saved": notes_today,
        "applications": applications,
        "emails_sent": emails,
        "texts_sent": texts,
        "files_created": files,
        "calendar_events": events,
        "still_open": [r["text"] for r in open_items],
        "failed_actions": failed[:5],
        "counts": {"reminders_today": len(due_today), "reminders_tomorrow": len(due_tomorrow), "notes": len(notes_today),
                   "applications": len(applications), "emails": len(emails), "texts": len(texts), "files": len(files), "events": len(events)},
    }

    out: dict[str, Any] = {"digest": digest}
    if a.save_as_doc:
        try:
            doc = await create_doc(s, CreateDocInput(title=f"Sabi daily digest – {day.strftime('%a %d %b %Y')}",
                                                     content_markdown=digest_markdown(digest)), ctx)
            out["doc"] = doc
        except ToolError as exc:
            out["doc_error"] = str(exc)
            out["needs"] = exc.needs
    if a.email_to:
        from tools import SendEmailInput, send_email  # local import: tools imports this module

        try:
            await send_email(s, SendEmailInput(to=a.email_to, subject=f"Your Sabi digest for {day.strftime('%a %d %b')}",
                                               body=digest_text(digest)), ctx)
            out["emailed_to"] = a.email_to
        except Exception as exc:  # noqa: BLE001
            out["email_error"] = str(exc)
    await s.col("reports").document(day.isoformat()).set({"digest": to_json(digest), "docUrl": (out.get("doc") or {}).get("url"),
                                                          "createdAt": datetime.now(timezone.utc)})
    return out


def digest_markdown(d: dict[str, Any]) -> str:
    def section(title: str, lines: list[str], empty: str) -> str:
        return f"## {title}\n" + ("\n".join(f"- {line}" for line in lines) if lines else f"_{empty}_") + "\n"

    rem = [f"{'✅' if r['done'] else '⏳'} {r['time']} — {r['text']}" for r in d["reminders_today"]]
    tmr = [f"{r['time']} — {r['text']}" for r in d["reminders_tomorrow"]]
    apps = [f"**{a['company']}** — {a['status']}" for a in d["applications"]]
    mails = [f"To {e['to']}: “{e['subject']}”" for e in d["emails_sent"]]
    texts = [f"To {t['to']}: “{t['message']}”" for t in d.get("texts_sent", [])]
    files = [f"[{f['title']}]({f['url']}) ({f['kind']})" for f in d["files_created"]]
    return (
        f"# Your day — {d['weekday']}, {d['date']}\n\n"
        + section("Reminders today", rem, "No reminders today.")
        + section("Still open", d["still_open"], "Nothing left open. Well done!")
        + section("Tomorrow", tmr, "Nothing scheduled yet.")
        + section("Notes saved", d["notes_saved"], "No new notes.")
        + section("Applications", apps, "No application updates.")
        + section("Emails sent", mails, "No emails sent.")
        + section("Texts sent", texts, "No text messages sent.")
        + section("Files created", files, "No files created.")
    )


def digest_text(d: dict[str, Any]) -> str:
    return digest_markdown(d).replace("## ", "").replace("# ", "").replace("**", "").replace("_", "")


WORKSPACE_TOOLS = {
    "search_drive": (SearchDriveInput, search_drive,
                     "Find files in the user's Google Drive by name or content (their own files, not just Sabi's)."),
    "read_drive_file": (ReadFileInput, read_drive_file,
                        "Read the text of a Google Doc, Sheet (all tabs), Slides or text file from the user's Drive."),
    "edit_doc": (EditDocInput, edit_doc,
                 "Edit a Google Doc in the user's Drive: append, replace exact wording, or rewrite. Only after the user confirms the change."),
    "edit_sheet": (EditSheetInput, edit_sheet,
                   "Edit a Google Sheet in the user's Drive: append rows or update a range. Only after the user confirms the change."),
    "create_doc": (CreateDocInput, create_doc,
                   "Create a Google Doc with content you write in Markdown (headings, lists, tables, bold)."),
    "create_sheet": (CreateSheetInput, create_sheet,
                     "Create a Google Sheet from columns and rows you write (budgets, lists, trackers, tables)."),
    "create_slides": (CreateSlidesInput, create_slides,
                      "Create a Google Slides deck from a title and a list of slides (title, bullets, notes)."),
    "create_calendar_event": (CreateEventInput, create_calendar_event,
                              "Add an event to the user's Google Calendar. Only after the user confirms title and time."),
    "end_of_day_report": (DigestInput, end_of_day_report,
                          "Summarise the user's day: reminders (done/missed/tomorrow), notes, applications, emails, texts, files."),
}
