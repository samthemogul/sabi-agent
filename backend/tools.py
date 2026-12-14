"""Sabi tool implementations.

One plain function per tool. The MCP server, the ElevenLabs webhook endpoints
and the REST API all call these same functions through `run_tool`, so every
transport gets identical behaviour and every call lands in activity_log.
"""

from __future__ import annotations

import json
import os
import smtplib
import time
from email.message import EmailMessage
from typing import Any, Callable

import httpx
from pydantic import BaseModel, Field, field_validator

from db import connect, now_iso, row_to_dict

ORDER_STATUSES = ("pending", "preparing", "delivered", "cancelled")


class ToolError(Exception):
    """A failure we want to report back to the agent verbatim."""


# --------------------------------------------------------------------------
# Input schemas (shared by MCP, webhooks and REST)
# --------------------------------------------------------------------------


class OrderItem(BaseModel):
    name: str = Field(description="Item name, e.g. 'jollof rice'")
    quantity: int = Field(default=1, ge=1, description="How many")


class CreateOrderInput(BaseModel):
    items: list[OrderItem] = Field(min_length=1, description="Items in the order")
    customer_name: str | None = Field(default=None, description="Customer name, if given")
    delivery_address: str | None = Field(default=None, description="Where to deliver, e.g. 'Bariga'")
    delivery_time: str | None = Field(default=None, description="Delivery time exactly as the user said it, e.g. '7pm'")


class ListOrdersInput(BaseModel):
    status: str | None = Field(default=None, description="Filter: pending, preparing, delivered or cancelled")


class SaveNoteInput(BaseModel):
    text: str = Field(min_length=1, description="The note text")
    remind_at: str | None = Field(default=None, description="ISO 8601 datetime for the reminder, if any")


class TrackApplicationInput(BaseModel):
    company: str = Field(min_length=1)
    role: str = Field(default="Not specified", description="Role title")
    status: str = Field(default="Applied")

    @field_validator("role", mode="before")
    @classmethod
    def _blank_role(cls, v: Any) -> Any:
        return v or "Not specified"


class UpdateApplicationInput(BaseModel):
    company: str = Field(min_length=1)
    status: str = Field(min_length=1, description="New status, e.g. Interview, Offer, Rejected")


class SendEmailInput(BaseModel):
    to: str = Field(description="Recipient email address")
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)

    @field_validator("to")
    @classmethod
    def _looks_like_email(cls, v: str) -> str:
        v = v.strip()
        if "@" not in v or "." not in v.split("@")[-1] or " " in v:
            raise ValueError(f"'{v}' is not a valid email address")
        return v


class EmptyInput(BaseModel):
    pass


# --------------------------------------------------------------------------
# Activity logging wrapper
# --------------------------------------------------------------------------


def _summarise(args: dict[str, Any]) -> str:
    text = json.dumps(args, ensure_ascii=False, default=str)
    return text if len(text) <= 400 else text[:397] + "..."


def log_activity(tool: str, source: str, args: dict[str, Any], success: bool,
                 error: str | None = None, duration_ms: float | None = None,
                 result: dict[str, Any] | None = None) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO activity_log (tool, source, input_summary, success, error, result, duration_ms, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (tool, source, _summarise(args), int(success), error,
             json.dumps(result, ensure_ascii=False, default=str) if result is not None else None,
             duration_ms, now_iso()),
        )


def run_tool(name: str, raw_args: dict[str, Any] | None, source: str) -> dict[str, Any]:
    """Validate, execute and log one tool call. Raises ToolError on failure."""
    raw_args = raw_args or {}
    spec = TOOLS.get(name)
    if spec is None:
        log_activity(name, source, raw_args, False, "unknown tool")
        raise ToolError(f"Unknown tool: {name}")

    model, fn, _ = spec
    started = time.perf_counter()
    try:
        args = model.model_validate(raw_args)
        result = fn(args)
    except Exception as exc:  # noqa: BLE001 - every failure must be logged and surfaced
        elapsed = (time.perf_counter() - started) * 1000
        msg = _friendly_error(exc)
        log_activity(name, source, raw_args, False, msg, elapsed)
        raise ToolError(msg) from exc

    elapsed = (time.perf_counter() - started) * 1000
    # List-style results can be large; the chat only needs them for counts.
    stored = result if name not in ("list_orders", "list_notes", "get_activity_log") else {"count": result.get("count")}
    log_activity(name, source, raw_args, True, None, elapsed, stored)
    return result


def _friendly_error(exc: Exception) -> str:
    if hasattr(exc, "errors"):
        try:
            errs = exc.errors()  # pydantic ValidationError
            return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'input'}: {e['msg']}" for e in errs)
        except Exception:  # noqa: BLE001
            pass
    return str(exc) or exc.__class__.__name__


# --------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------


def _order_summary(order: dict[str, Any]) -> str:
    items = ", ".join(f"{i['quantity']} {i['name']}" for i in order["items"])
    parts = [items]
    if order.get("delivery_address"):
        parts.append(f"to {order['delivery_address']}")
    if order.get("delivery_time"):
        parts.append(f"by {order['delivery_time']}")
    return " ".join(parts)


def create_order(a: CreateOrderInput) -> dict[str, Any]:
    ts = now_iso()
    items = [i.model_dump() for i in a.items]
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO orders (items, customer_name, delivery_address, delivery_time, status, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, 'pending', ?, ?)",
            (json.dumps(items), a.customer_name, a.delivery_address, a.delivery_time, ts, ts),
        )
        order = row_to_dict(conn.execute("SELECT * FROM orders WHERE id = ?", (cur.lastrowid,)).fetchone())
    return {"order_id": order["id"], "summary": _order_summary(order), "status": order["status"]}


def list_orders(a: ListOrdersInput) -> dict[str, Any]:
    with connect() as conn:
        if a.status:
            rows = conn.execute("SELECT * FROM orders WHERE status = ? ORDER BY id DESC", (a.status.lower(),))
        else:
            rows = conn.execute("SELECT * FROM orders ORDER BY id DESC")
        orders = [row_to_dict(r) for r in rows.fetchall()]
    return {"orders": orders, "count": len(orders)}


def save_note(a: SaveNoteInput) -> dict[str, Any]:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO notes (text, remind_at, created_at) VALUES (?, ?, ?)",
            (a.text, a.remind_at, now_iso()),
        )
    return {"note_id": cur.lastrowid, "text": a.text, "remind_at": a.remind_at}


def list_notes(_: EmptyInput) -> dict[str, Any]:
    with connect() as conn:
        notes = [row_to_dict(r) for r in conn.execute("SELECT * FROM notes ORDER BY id DESC").fetchall()]
    return {"notes": notes, "count": len(notes)}


def track_application(a: TrackApplicationInput) -> dict[str, Any]:
    ts = now_iso()
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO applications (company, role, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (a.company, a.role, a.status, ts, ts),
        )
    return {"application_id": cur.lastrowid, "company": a.company, "role": a.role, "status": a.status}


def update_application_status(a: UpdateApplicationInput) -> dict[str, Any]:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM applications WHERE lower(company) = lower(?) ORDER BY id DESC LIMIT 1",
            (a.company.strip(),),
        ).fetchone()
        if row is None:
            row = conn.execute(
                "SELECT * FROM applications WHERE lower(company) LIKE lower(?) ORDER BY id DESC LIMIT 1",
                (f"%{a.company.strip()}%",),
            ).fetchone()
        if row is None:
            raise ToolError(f"No application found for company '{a.company}'")
        conn.execute(
            "UPDATE applications SET status = ?, updated_at = ? WHERE id = ?",
            (a.status, now_iso(), row["id"]),
        )
        updated = row_to_dict(conn.execute("SELECT * FROM applications WHERE id = ?", (row["id"],)).fetchone())
    return {"application": updated}


def _send_via_resend(a: SendEmailInput) -> str:
    resp = httpx.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {os.environ['RESEND_API_KEY']}"},
        json={
            "from": os.getenv("EMAIL_FROM", "Sabi <onboarding@resend.dev>"),
            "to": [a.to],
            "subject": a.subject,
            "text": a.body,
        },
        timeout=15,
    )
    if resp.status_code >= 400:
        raise ToolError(f"Email provider rejected the message ({resp.status_code}): {resp.text[:200]}")
    return resp.json().get("id", "")


def _send_via_smtp(a: SendEmailInput) -> str:
    msg = EmailMessage()
    msg["From"] = os.getenv("EMAIL_FROM") or os.environ["SMTP_USER"]
    msg["To"] = a.to
    msg["Subject"] = a.subject
    msg.set_content(a.body)
    port = int(os.getenv("SMTP_PORT", "587"))
    with smtplib.SMTP(os.environ["SMTP_HOST"], port, timeout=15) as smtp:
        smtp.starttls()
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        smtp.send_message(msg)
    return msg.get("Message-ID", "") or "smtp-sent"


def send_email(a: SendEmailInput) -> dict[str, Any]:
    if os.getenv("RESEND_API_KEY"):
        message_id = _send_via_resend(a)
        provider = "resend"
    elif os.getenv("SMTP_HOST"):
        message_id = _send_via_smtp(a)
        provider = "smtp"
    else:
        raise ToolError("Email is not configured on the server (set RESEND_API_KEY or SMTP_*)")

    with connect() as conn:
        conn.execute(
            "INSERT INTO emails (recipient, subject, body, provider_message_id, created_at) VALUES (?, ?, ?, ?, ?)",
            (a.to, a.subject, a.body, message_id, now_iso()),
        )
    return {"sent": True, "to": a.to, "subject": a.subject, "message_id": message_id, "provider": provider}


def get_activity_log(_: EmptyInput, limit: int = 50) -> dict[str, Any]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM activity_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return {"activity": [row_to_dict(r) for r in rows]}


# Registry: name -> (input model, implementation, description)
TOOLS: dict[str, tuple[type[BaseModel], Callable[[Any], dict[str, Any]], str]] = {
    "create_order": (CreateOrderInput, create_order,
                     "Create a food/product order. Only call after the user has confirmed the details."),
    "list_orders": (ListOrdersInput, list_orders, "List orders, optionally filtered by status."),
    "save_note": (SaveNoteInput, save_note, "Save a note or reminder. remind_at is an ISO 8601 datetime."),
    "list_notes": (EmptyInput, list_notes, "List saved notes and reminders."),
    "track_application": (TrackApplicationInput, track_application,
                          "Start tracking a job application (default status 'Applied')."),
    "update_application_status": (UpdateApplicationInput, update_application_status,
                                  "Update the status of a tracked job application by company name."),
    "send_email": (SendEmailInput, send_email,
                   "Send an email. Only call after the user has confirmed recipient, subject and body."),
    "get_activity_log": (EmptyInput, get_activity_log, "Recent tool calls with timestamps."),
}


# --------------------------------------------------------------------------
# Dashboard-only helpers (not agent tools)
# --------------------------------------------------------------------------


def set_order_status(order_id: int, status: str) -> dict[str, Any]:
    status = status.lower()
    if status not in ORDER_STATUSES:
        raise ToolError(f"Status must be one of {', '.join(ORDER_STATUSES)}")
    with connect() as conn:
        cur = conn.execute("UPDATE orders SET status = ?, updated_at = ? WHERE id = ?", (status, now_iso(), order_id))
        if cur.rowcount == 0:
            raise ToolError(f"Order {order_id} not found")
        return row_to_dict(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone())


def seed_examples() -> None:
    """Seed clearly-labelled example rows so an empty dashboard isn't blank."""
    with connect() as conn:
        if conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]:
            return
        ts = now_iso()
        conn.execute(
            "INSERT INTO orders (items, customer_name, delivery_address, delivery_time, status, is_example, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, 'preparing', 1, ?, ?)",
            (json.dumps([{"name": "suya", "quantity": 2}, {"name": "zobo", "quantity": 1}]),
             "Mama Tobi", "Yaba", "6:30pm", ts, ts),
        )
        conn.execute(
            "INSERT INTO notes (text, remind_at, is_example, created_at) VALUES (?, ?, 1, ?)",
            ("Restock pepper and onions from Mile 12", None, ts),
        )
        conn.execute(
            "INSERT INTO applications (company, role, status, is_example, created_at, updated_at)"
            " VALUES (?, ?, 'Interview', 1, ?, ?)",
            ("Paystack", "Backend Engineer Intern", ts, ts),
        )


def clear_examples() -> None:
    with connect() as conn:
        for table in ("orders", "notes", "applications"):
            conn.execute(f"DELETE FROM {table} WHERE is_example = 1")
