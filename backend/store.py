"""Firestore data access, scoped to one user.

Layout (see docs/ROADMAP.md §5.1):
  users/{uid}                         profile
  users/{uid}/notes|applications|emails|activity/{id}   (Library + audit log)

Every list is bounded (limit + cursor). All I/O is async (Firestore AsyncClient), so a slow
query never blocks other requests on the same worker.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from google.api_core.exceptions import NotFound
from google.cloud import firestore
from google.cloud.firestore_v1 import AsyncDocumentReference
from google.cloud.firestore_v1.base_query import FieldFilter

from config import settings

_client: firestore.AsyncClient | None = None


def client() -> firestore.AsyncClient:
    """One client per process: it owns a gRPC channel pool, so reuse it."""
    global _client
    if _client is None:
        _client = firestore.AsyncClient(project=settings.firebase_project_id)
    return _client


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_json(value: Any) -> Any:
    """Firestore values -> JSON-safe values (timestamps as ISO strings)."""
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat(timespec="seconds")
    if isinstance(value, dict):
        return {k: to_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_json(v) for v in value]
    return value


def clamp(limit: int | None) -> int:
    return max(1, min(limit or settings.default_page_size, settings.max_page_size))


class UserStore:
    def __init__(self, uid: str, db: firestore.AsyncClient | None = None):
        self.uid = uid
        self.db = db or client()
        self.user_ref: AsyncDocumentReference = self.db.collection("users").document(uid)

    def col(self, name: str):
        return self.user_ref.collection(name)

    # ------------------------------------------------------------ profile

    async def ensure_profile(self, email: str | None, name: str | None) -> dict[str, Any]:
        snap = await self.user_ref.get()
        if snap.exists:
            return snap.to_dict() or {}
        profile = {"email": email, "displayName": name, "createdAt": utcnow(), "preferredLanguage": "auto"}
        await self.user_ref.set(profile, merge=True)
        return profile

    # ------------------------------------------------------------ generic helpers

    async def add(self, collection: str, data: dict[str, Any]) -> dict[str, Any]:
        ref = self.col(collection).document()
        now = utcnow()
        doc = {**data, "createdAt": now, "updatedAt": now}
        await ref.set(doc)
        return {"id": ref.id, **doc}

    async def get(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        snap = await self.col(collection).document(doc_id).get()
        return {"id": snap.id, **(snap.to_dict() or {})} if snap.exists else None

    async def update(self, collection: str, doc_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        ref = self.col(collection).document(doc_id)
        try:
            await ref.update({**changes, "updatedAt": utcnow()})
        except NotFound as exc:
            raise LookupError(f"{collection[:-1]} {doc_id} not found") from exc
        snap = await ref.get()
        return {"id": snap.id, **(snap.to_dict() or {})}

    async def list(self, collection: str, *, limit: int | None = None, after: str | None = None,
                   where: tuple[str, str, Any] | None = None) -> tuple[list[dict[str, Any]], str | None]:
        """Newest first. Returns (rows, next_cursor). Cursor = id of the last row returned."""
        n = clamp(limit)
        q = self.col(collection)
        if where:
            q = q.where(filter=FieldFilter(*where))
        q = q.order_by("createdAt", direction=firestore.Query.DESCENDING)
        if after:
            cursor = await self.col(collection).document(after).get()
            if cursor.exists:
                q = q.start_after(cursor)
        rows = [{"id": s.id, **(s.to_dict() or {})} async for s in q.limit(n + 1).stream()]
        next_cursor = rows[n - 1]["id"] if len(rows) > n else None
        return rows[:n], next_cursor

    # ------------------------------------------------------------ specific queries

    async def latest_application_for(self, company: str) -> dict[str, Any] | None:
        key = company.strip().lower()
        q = (self.col("applications").where(filter=FieldFilter("companyKey", "==", key))
             .order_by("createdAt", direction=firestore.Query.DESCENDING).limit(1))
        async for s in q.stream():
            return {"id": s.id, **(s.to_dict() or {})}
        # Fuzzy fallback ("eleven labs" vs "ElevenLabs"): scan the user's most recent applications.
        rows, _ = await self.list("applications", limit=settings.max_page_size)
        squash = key.replace(" ", "")
        return next((r for r in rows if squash in r.get("companyKey", "").replace(" ", "")), None)

    async def delete_chat(self, chat_id: str) -> int:
        """Delete a chat document and its messages subcollection; returns messages deleted."""
        chat_ref = self.col("chats").document(chat_id)
        deleted = 0
        while True:  # batches of 400 (Firestore batch limit is 500 writes)
            docs = [d async for d in chat_ref.collection("messages").limit(400).stream()]
            if not docs:
                break
            batch = self.db.batch()
            for d in docs:
                batch.delete(d.reference)
            await batch.commit()
            deleted += len(docs)
        await chat_ref.delete()
        return deleted

    async def log_activity(self, entry: dict[str, Any]) -> None:
        await self.col("activity").document().set({**entry, "createdAt": utcnow()})
