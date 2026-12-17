"""Idempotent side-effect tools.

LLM agents repeat calls: the same tool twice in one turn, a retry after a slow response, a webhook
redelivery. For actions with side effects (send an email, create a doc, start research...) the
same action with the same arguments, in the same chat, within a short window runs **once**; later
calls get the first call's result marked `duplicate: true`, and the agent is told not to repeat it.

Mechanics: users/{uid}/idempotency/{key}, created with `create()` (atomic: fails if it exists),
so two concurrent calls can't both run. key = sha256(chat, tool, normalised args).
Rows carry `expiresAt`; a Firestore TTL policy on that field cleans them up (see ROADMAP).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import timedelta
from typing import Any, Awaitable, Callable

from google.api_core.exceptions import AlreadyExists

from store import UserStore, to_json, utcnow

# Tool -> dedupe window in seconds. Read-only tools aren't listed (repeating them is harmless).
WINDOWS: dict[str, int] = {
    "send_email": 600,
    "send_sms": 600,
    "create_calendar_event": 600,
    "create_doc": 300,
    "create_sheet": 300,
    "create_slides": 300,
    "research": 600,
    "save_note": 120,
    "track_application": 120,
    "update_application_status": 60,
    "edit_doc": 300,
    "edit_sheet": 300,
}

DUPLICATE_NOTE = ("This exact action was already done a moment ago, so it was NOT repeated. "
                  "Don't call it again; refer to the earlier result.")
IN_PROGRESS_NOTE = "This exact action is already in progress. Don't call it again; wait for it."


def _norm(v: Any) -> Any:
    if isinstance(v, str):
        return re.sub(r"\s+", " ", v).strip().lower()
    if isinstance(v, dict):
        return {k: _norm(x) for k, x in sorted(v.items()) if x not in (None, "", [], {})}
    if isinstance(v, list):
        return [_norm(x) for x in v]
    return v


def key_for(chat_id: str | None, tool: str, args: dict[str, Any]) -> str:
    raw = json.dumps([chat_id or "-", tool, _norm(args)], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


async def run_once(store: UserStore, tool: str, chat_id: str | None, args: dict[str, Any],
                   fn: Callable[[], Awaitable[dict[str, Any]]], wait_s: float = 20.0) -> dict[str, Any]:
    window = WINDOWS.get(tool)
    if not window:
        return await fn()
    ref = store.col("idempotency").document(key_for(chat_id, tool, args))
    now = utcnow()
    row = {"tool": tool, "chatId": chat_id, "status": "running", "createdAt": now,
           "expiresAt": now + timedelta(seconds=window)}
    try:
        await ref.create(row)
    except AlreadyExists:
        snap = await ref.get()
        prev = snap.to_dict() or {}
        fresh = prev.get("expiresAt") and prev["expiresAt"] > utcnow()
        if fresh and prev.get("status") in ("running", "done"):
            first = await _await_first(ref, prev, wait_s)
            if first is not None:
                return first
            snap = await ref.get()  # the first attempt failed: this call retries it
        # Expired or failed earlier: take it over, but only if nobody else just did (precondition).
        try:
            # update() (not set()) because only update/delete accept a last-update-time precondition.
            await ref.update({**row, "result": None}, option=store.db.write_option(last_update_time=snap.update_time))
        except Exception:  # noqa: BLE001 - another call took it over first
            first = await _await_first(ref, (await ref.get()).to_dict() or {}, wait_s)
            return first or {"duplicate": True, "status": "in_progress", "note": IN_PROGRESS_NOTE}

    try:
        result = await fn()
    except Exception:
        await ref.update({"status": "failed"})  # a failure doesn't block a retry
        raise
    await ref.update({"status": "done", "result": to_json(result)})
    return result


async def _await_first(ref, prev: dict[str, Any], wait_s: float) -> dict[str, Any] | None:
    """The first call's result (waiting briefly if it's still running), or None if it failed."""
    for _ in range(int(wait_s / 0.5)):
        if prev.get("status") == "done":
            return {**(prev.get("result") or {}), "duplicate": True, "note": DUPLICATE_NOTE}
        if prev.get("status") == "failed":
            return None
        await asyncio.sleep(0.5)
        prev = (await ref.get()).to_dict() or {}
    return {"duplicate": True, "status": "in_progress", "note": IN_PROGRESS_NOTE}
