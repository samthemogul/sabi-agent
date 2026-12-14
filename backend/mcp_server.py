"""MCP server exposing Sabi's tools over streamable HTTP.

Mounted inside the FastAPI app at /mcp (see main.py), so one deploy serves
the MCP endpoint, the ElevenLabs webhook endpoints and the dashboard API.
Can also be run standalone: `python mcp_server.py` (stdio) for local MCP clients.
"""

from __future__ import annotations

from functools import partial
from typing import Annotated, Any

import anyio
from mcp.server.mcpserver import MCPServer
from pydantic import Field

from tools import OrderItem, run_tool

mcp = MCPServer(
    name="sabi",
    title="Sabi — Pidgin voice agent tools",
    instructions=(
        "Tools for a Nigerian Pidgin/English voice assistant: orders, notes, job applications, email. "
        "Confirm details with the user before create_order or send_email. Never invent details."
    ),
)


async def _call(name: str, **kwargs: Any) -> dict[str, Any]:
    args = {k: v for k, v in kwargs.items() if v is not None}
    # Tool bodies hit SQLite / the email API synchronously; keep the event loop free.
    return await anyio.to_thread.run_sync(partial(run_tool, name, args, "mcp"))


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


@mcp.tool(description="List orders, optionally filtered by status (pending, preparing, delivered, cancelled).")
async def list_orders(status: str | None = None) -> dict[str, Any]:
    return await _call("list_orders", status=status)


@mcp.tool(description="Save a note or reminder. remind_at is an ISO 8601 datetime string.")
async def save_note(text: str, remind_at: str | None = None) -> dict[str, Any]:
    return await _call("save_note", text=text, remind_at=remind_at)


@mcp.tool(description="List saved notes and reminders.")
async def list_notes() -> dict[str, Any]:
    return await _call("list_notes")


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
async def get_activity_log() -> dict[str, Any]:
    return await _call("get_activity_log")


if __name__ == "__main__":
    from dotenv import load_dotenv

    from db import init_db

    load_dotenv()
    init_db()
    mcp.run()
