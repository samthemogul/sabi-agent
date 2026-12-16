"""MCP server exposing Sabi's tools over streamable HTTP.

Mounted inside the FastAPI app at /mcp (see main.py). Identity comes from the same session token
as the webhooks: main.py's MCP auth middleware verifies it and stores the session in a contextvar,
which every tool reads to get the caller's UserStore.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from auth import Session
from store import UserStore
from tools import OrderItem, run_tool

current_session: ContextVar[Session | None] = ContextVar("current_session", default=None)

mcp = MCPServer(
    name="sabi",
    title="Sabi — multilingual Nigerian assistant tools",
    instructions=(
        "Tools for a Nigerian Pidgin/English/Yoruba/Hausa/Igbo assistant: orders, notes, job applications, email. "
        "Confirm details with the user before create_order or send_email. Never invent details."
    ),
)


async def _call(name: str, **kwargs: Any) -> dict[str, Any]:
    sess = current_session.get()
    if sess is None:  # middleware guarantees this; defensive for direct/stdio use
        raise PermissionError("No authenticated session")
    args = {k: v for k, v in kwargs.items() if v is not None}
    return await run_tool(UserStore(sess.uid), name, args, "mcp", {"chat_id": sess.chat_id})


@mcp.tool(description="Create an order. Only call after the user has confirmed the details.")
async def create_order(
    items: Annotated[list[OrderItem], Field(description="Items with name and quantity")],
    customer_name: str | None = None,
    delivery_address: str | None = None,
    delivery_time: Annotated[str | None, Field(description="Delivery time exactly as said, e.g. '7pm'")] = None,
) -> dict[str, Any]:
    return await _call(
        "create_order",
        items=[i.model_dump() if hasattr(i, "model_dump") else i for i in items],
        customer_name=customer_name,
        delivery_address=delivery_address,
        delivery_time=delivery_time,
    )


@mcp.tool(description="List the user's most recent orders, optionally filtered by status.")
async def list_orders(status: str | None = None, limit: int = 10) -> dict[str, Any]:
    return await _call("list_orders", status=status, limit=limit)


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
