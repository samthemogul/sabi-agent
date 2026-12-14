"""Sabi backend: dashboard REST API + ElevenLabs webhook tools + MCP server.

Routes
  GET  /health
  GET  /api/state                     everything the dashboard needs in one poll
  GET  /api/orders | /api/notes | /api/applications | /api/activity
  PATCH /api/orders/{id}              change order status from the dashboard
  POST /api/examples/clear            remove seeded example rows
  POST /tools/{tool_name}             ElevenLabs "server tool" webhooks (JSON body = tool args)
  *    /mcp                           MCP streamable HTTP endpoint (same tools)
"""

from __future__ import annotations

import os
import secrets
from contextlib import asynccontextmanager
from typing import Any

from dotenv import load_dotenv

load_dotenv()

from fastapi import Body, FastAPI, Header, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402
from pydantic import BaseModel  # noqa: E402
from starlette.types import ASGIApp, Receive, Scope, Send  # noqa: E402

import tools  # noqa: E402
from db import init_db  # noqa: E402
from mcp_server import mcp  # noqa: E402

TOOL_SECRET = os.getenv("TOOL_SECRET", "")

init_db()
if os.getenv("SEED_EXAMPLES", "true").lower() == "true":
    tools.seed_examples()

# Public server behind a platform proxy, so Host-header pinning is off; auth is TOOL_SECRET.
mcp_app = mcp.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Sabi API", version="1.0.0", lifespan=lifespan)

origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _check_secret(provided: str | None) -> None:
    if TOOL_SECRET and not (provided and secrets.compare_digest(provided, TOOL_SECRET)):
        raise HTTPException(status_code=401, detail="Invalid or missing tool secret")


# ---------------------------------------------------------------- dashboard


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "email_configured": bool(os.getenv("RESEND_API_KEY") or os.getenv("SMTP_HOST"))}


@app.get("/api/state")
def state() -> dict[str, Any]:
    return {
        "orders": tools.list_orders(tools.ListOrdersInput())["orders"],
        "notes": tools.list_notes(tools.EmptyInput())["notes"],
        "applications": _applications(),
        "activity": tools.get_activity_log(tools.EmptyInput())["activity"],
    }


@app.get("/api/orders")
def orders(status: str | None = None) -> list[dict[str, Any]]:
    return tools.list_orders(tools.ListOrdersInput(status=status))["orders"]


@app.get("/api/notes")
def notes() -> list[dict[str, Any]]:
    return tools.list_notes(tools.EmptyInput())["notes"]


def _applications() -> list[dict[str, Any]]:
    from db import connect, row_to_dict

    with connect() as conn:
        return [row_to_dict(r) for r in conn.execute("SELECT * FROM applications ORDER BY id DESC").fetchall()]


@app.get("/api/applications")
def applications() -> list[dict[str, Any]]:
    return _applications()


@app.get("/api/activity")
def activity() -> list[dict[str, Any]]:
    return tools.get_activity_log(tools.EmptyInput())["activity"]


class StatusUpdate(BaseModel):
    status: str


@app.patch("/api/orders/{order_id}")
def update_order(order_id: int, body: StatusUpdate) -> dict[str, Any]:
    try:
        order = tools.set_order_status(order_id, body.status)
    except tools.ToolError as exc:
        tools.log_activity("update_order_status", "dashboard", {"order_id": order_id, "status": body.status},
                           False, str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    tools.log_activity("update_order_status", "dashboard", {"order_id": order_id, "status": body.status}, True)
    return order


@app.post("/api/examples/clear")
def clear_examples() -> dict[str, bool]:
    tools.clear_examples()
    return {"ok": True}


# ---------------------------------------------------------------- agent tools (webhooks)


@app.get("/tools")
def list_tools() -> list[dict[str, Any]]:
    return [
        {"name": name, "description": desc, "input_schema": model.model_json_schema()}
        for name, (model, _, desc) in tools.TOOLS.items()
    ]


@app.post("/tools/{tool_name}")
def call_tool(
    tool_name: str,
    args: dict[str, Any] | None = Body(default=None),
    x_sabi_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    """ElevenLabs server-tool webhook. Always 200 so the agent can read and voice the error."""
    _check_secret(x_sabi_secret)
    try:
        return {"ok": True, "result": tools.run_tool(tool_name, args, "webhook")}
    except tools.ToolError as exc:
        return {"ok": False, "error": str(exc)}


# ---------------------------------------------------------------- MCP


class _MCPAuth:
    """Optional bearer/secret check in front of the MCP app."""

    def __init__(self, inner: ASGIApp) -> None:
        self.inner = inner

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if TOOL_SECRET and scope["type"] == "http":
            headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
            token = headers.get("x-sabi-secret") or headers.get("authorization", "").removeprefix("Bearer ").strip()
            if not secrets.compare_digest(token, TOOL_SECRET):
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json")]})
                await send({"type": "http.response.body", "body": b'{"error":"unauthorized"}'})
                return
        await self.inner(scope, receive, send)


# Mounted last at the root so the explicit routes above win; the MCP app only answers /mcp.
app.mount("/", _MCPAuth(mcp_app))
