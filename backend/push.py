"""Web push (VAPID) for reminders: works for the installed PWA on Android, desktop and iOS 16.4+.

Reminders are scheduled into a top-level `reminders_due` collection ({uid, noteId, text, at}). A
background loop (every worker runs one) picks up due rows and *claims* each with a conditional
delete (only if unchanged since read) before sending, so two workers never notify twice. Subscriptions live under
users/{uid}/push/{id}; ones the push service reports gone (404/410) are deleted.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any

import anyio
from google.api_core.exceptions import Aborted, Conflict, FailedPrecondition, NotFound
from google.cloud.firestore_v1.base_query import FieldFilter

from config import settings
from store import client, utcnow

log = logging.getLogger("sabi.push")

REMINDERS = "reminders_due"


def configured() -> bool:
    return bool(settings.vapid_private_key and settings.vapid_public_key)


def _sub_id(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode()).hexdigest()[:32]


def _subs(uid: str):
    return client().collection("users").document(uid).collection("push")


async def subscribe(uid: str, sub: dict[str, Any], user_agent: str | None) -> dict[str, Any]:
    endpoint = sub.get("endpoint")
    keys = sub.get("keys") or {}
    if not (isinstance(endpoint, str) and endpoint.startswith("https://") and keys.get("p256dh") and keys.get("auth")):
        raise ValueError("Invalid push subscription")
    await _subs(uid).document(_sub_id(endpoint)).set({
        "endpoint": endpoint, "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]},
        "userAgent": (user_agent or "")[:200], "createdAt": utcnow(),
    })
    return {"ok": True}


async def unsubscribe(uid: str, endpoint: str) -> None:
    await _subs(uid).document(_sub_id(endpoint)).delete()


def _webpush(sub: dict[str, Any], payload: str) -> None:
    """Blocking send (pywebpush uses requests). Tests replace this."""
    from pywebpush import webpush

    webpush(subscription_info={"endpoint": sub["endpoint"], "keys": sub["keys"]}, data=payload,
            vapid_private_key=settings.vapid_private_key, vapid_claims={"sub": settings.vapid_subject},
            ttl=60 * 60, timeout=10)


async def send_to_user(uid: str, title: str, body: str, url: str = "/", tag: str | None = None) -> int:
    """Send one notification to every device of a user. Returns how many accepted it."""
    if not configured():
        return 0
    payload = json.dumps({"title": title, "body": body[:240], "url": url, "tag": tag})
    sent = 0
    async for snap in _subs(uid).limit(20).stream():
        sub = snap.to_dict() or {}
        try:
            await anyio.to_thread.run_sync(_webpush, sub, payload)
            sent += 1
        except Exception as exc:  # noqa: BLE001
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status in (404, 410):  # unsubscribed or expired: forget this device
                await snap.reference.delete()
            else:
                log.warning("push to %s… failed: %s", uid[:6], str(exc)[:160])
    return sent


# ---------------------------------------------------------------- reminders


def _parse_when(remind_at: str | None) -> datetime | None:
    if not remind_at:
        return None
    try:
        dt = datetime.fromisoformat(remind_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:  # the agent is told to send Lagos time with an offset; assume Lagos if not
        from zoneinfo import ZoneInfo

        dt = dt.replace(tzinfo=ZoneInfo("Africa/Lagos"))
    return dt.astimezone(timezone.utc)


async def schedule_reminder(uid: str, note_id: str, text: str, remind_at: str | None) -> bool:
    when = _parse_when(remind_at)
    if when is None:
        return False
    await client().collection(REMINDERS).document(f"{uid}_{note_id}").set(
        {"uid": uid, "noteId": note_id, "text": text[:500], "at": when, "createdAt": utcnow()})
    return True


async def cancel_reminder(uid: str, note_id: str) -> None:
    await client().collection(REMINDERS).document(f"{uid}_{note_id}").delete()


async def _claim(snap) -> dict[str, Any] | None:
    """Compare-and-delete: succeeds only if the row is unchanged since we read it, so exactly one
    worker wins. (No transaction: concurrent read-locks would deadlock workers in lockstep.)"""
    try:
        await snap.reference.delete(option=client().write_option(last_update_time=snap.update_time))
    except (FailedPrecondition, NotFound, Aborted, Conflict):
        return None  # another worker claimed it
    return snap.to_dict()


async def run_due(now: datetime | None = None, limit: int = 100) -> int:
    """Send every reminder that's due. Returns how many reminders were processed."""
    now = now or datetime.now(timezone.utc)
    q = client().collection(REMINDERS).where(filter=FieldFilter("at", "<=", now)).order_by("at").limit(limit)
    done = 0
    async for snap in q.stream():
        row = await _claim(snap)
        if not row:
            continue
        done += 1
        sent = await send_to_user(row["uid"], "⏰ Reminder from Sabi", row["text"], url="/library?tab=reminders",
                                  tag=f"reminder-{row['noteId']}")
        note = client().collection("users").document(row["uid"]).collection("notes").document(row["noteId"])
        try:
            await note.update({"notifiedAt": utcnow(), "notifiedDevices": sent})
        except Exception:  # noqa: BLE001 - the note may have been deleted meanwhile
            pass
    return done


async def scheduler_loop(interval: float = 30.0) -> None:
    log.info("reminder push scheduler running (every %ss)", interval)
    while True:
        try:
            n = await run_due()
            if n:
                log.info("sent %d due reminder(s)", n)
        except Exception:  # noqa: BLE001 - never let the loop die
            log.exception("reminder scheduler tick failed")
        await asyncio.sleep(interval)
