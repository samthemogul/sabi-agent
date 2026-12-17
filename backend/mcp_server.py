"""MCP server exposing Sabi's tools over streamable HTTP.

Mounted inside the FastAPI app at /mcp (see main.py). Identity comes from the same session token
as the webhooks: main.py's MCP auth middleware verifies it and stores the session in a contextvar,
which every tool reads to get the caller's UserStore.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from mcp.server.mcpserver import MCPServer

from auth import Session
from store import UserStore
from tools import run_tool

current_session: ContextVar[Session | None] = ContextVar("current_session", default=None)

mcp = MCPServer(
    name="sabi",
    title="Sabi — multilingual Nigerian assistant tools",
    instructions=(
        "Tools for a Nigerian Pidgin/English/Yoruba/Hausa/Igbo assistant: notes and reminders, job applications, email. "
        "Confirm details with the user before send_email. Never invent details."
    ),
)


async def _call(name: str, **kwargs: Any) -> dict[str, Any]:
    sess = current_session.get()
    if sess is None:  # middleware guarantees this; defensive for direct/stdio use
        raise PermissionError("No authenticated session")
    args = {k: v for k, v in kwargs.items() if v is not None}
    return await run_tool(UserStore(sess.uid), name, args, "mcp", {"chat_id": sess.chat_id})


@mcp.tool(description="Save a note or reminder. remind_at is an ISO 8601 datetime string.")
async def save_note(text: str, remind_at: str | None = None) -> dict[str, Any]:
    return await _call("save_note", text=text, remind_at=remind_at)


@mcp.tool(description="List the user's most recent notes and reminders.")
async def list_notes(limit: int = 10) -> dict[str, Any]:
    return await _call("list_notes", limit=limit)


@mcp.tool(description="Start tracking a job application. Status defaults to 'Applied'.")
async def track_application(company: str, role: str = "Not specified", status: str = "Applied") -> dict[str, Any]:
    return await _call("track_application", company=company, role=role, status=status)


@mcp.tool(description="Update a tracked job application's status, looked up by company name.")
async def update_application_status(company: str, status: str) -> dict[str, Any]:
    return await _call("update_application_status", company=company, status=status)


@mcp.tool(description="Send an email. Only call after the user has confirmed recipient, subject and body.")
async def send_email(to: str, subject: str, body: str) -> dict[str, Any]:
    return await _call("send_email", to=to, subject=subject, body=body)


@mcp.tool(description="Recent tool calls with timestamps and success/failure.")
async def get_activity_log(limit: int = 10) -> dict[str, Any]:
    return await _call("get_activity_log", limit=limit)


@mcp.tool(description="Create a Google Doc with content you write in Markdown.")
async def create_doc(title: str, content_markdown: str) -> dict[str, Any]:
    return await _call("create_doc", title=title, content_markdown=content_markdown)


@mcp.tool(description="Create a Google Sheet from columns and rows.")
async def create_sheet(title: str, columns: list[str], rows: list[list[Any]]) -> dict[str, Any]:
    return await _call("create_sheet", title=title, columns=columns, rows=rows)


@mcp.tool(description="Create a Google Slides deck. slides: [{title, bullets[], notes?}]")
async def create_slides(title: str, slides: list[dict[str, Any]], subtitle: str | None = None) -> dict[str, Any]:
    return await _call("create_slides", title=title, slides=slides, subtitle=subtitle)


@mcp.tool(description="Add an event to the user's Google Calendar (ISO 8601 start/end).")
async def create_calendar_event(title: str, start: str, end: str | None = None, description: str | None = None,
                                reminder_minutes: int | None = 30) -> dict[str, Any]:
    return await _call("create_calendar_event", title=title, start=start, end=end, description=description,
                       reminder_minutes=reminder_minutes)


@mcp.tool(description="Summarise the user's day (reminders, notes, applications, emails, files).")
async def end_of_day_report(date: str | None = None, save_as_doc: bool = False, email_to: str | None = None) -> dict[str, Any]:
    return await _call("end_of_day_report", date=date, save_as_doc=save_as_doc, email_to=email_to)


@mcp.tool(description="Send a text message (SMS). Only after the user confirms number and message.")
async def send_sms(to: str, message: str) -> dict[str, Any]:
    return await _call("send_sms", to=to, message=message)


@mcp.tool(description="Research anything that needs the web (products with prices and store links, comparisons, "
                      "current facts). Runs in the background; returns a job id at once.")
async def research(task: str) -> dict[str, Any]:
    return await _call("research", task=task)



@mcp.tool(description="Find files in the user's Google Drive by name or content.")
async def search_drive(query: str, limit: int = 8) -> dict[str, Any]:
    return await _call("search_drive", query=query, limit=limit)


@mcp.tool(description="Read a Google Doc, Sheet, Slides or text file from the user's Drive.")
async def read_drive_file(file_id: str) -> dict[str, Any]:
    return await _call("read_drive_file", file_id=file_id)


@mcp.tool(description="Edit a Google Doc (append | replace | rewrite). Only after the user confirms.")
async def edit_doc(file_id: str, mode: str, text: str, find: str | None = None) -> dict[str, Any]:
    return await _call("edit_doc", file_id=file_id, mode=mode, text=text, find=find)


@mcp.tool(description="Edit a Google Sheet (append_rows | update_range). Only after the user confirms.")
async def edit_sheet(file_id: str, mode: str, rows: list[list[Any]], tab: str | None = None, range: str | None = None) -> dict[str, Any]:
    return await _call("edit_sheet", file_id=file_id, mode=mode, rows=rows, tab=tab, range=range)
