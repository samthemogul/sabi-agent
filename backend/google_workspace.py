"""Google Workspace integration: OAuth connect flow + Drive / Sheets / Calendar calls.

Design
* Scopes are minimal and incremental:
    BASE      openid, email, drive.file   → create Docs/Sheets/Slides (only files Sabi made)
    CALENDAR  calendar.events             → requested only the first time a user wants an event
  `drive.file` is a non-sensitive scope, so file creation needs no Google security review.
* The refresh token is the only long-lived secret. It is Fernet-encrypted before it touches
  Firestore (users/{uid}/integrations/google), and Firestore rules make that path unreadable from
  any client. Access tokens live only in process memory, refreshed ~1 min before expiry.
* OAuth `state` is a short-lived signed JWT binding the callback to the user who started it
  (CSRF / account-mixup protection), plus the scopes requested and where to return in the app.
* Plain httpx against Google's REST endpoints (no google-api-python-client): async, small, and
  each call is explicit and mockable in tests.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from cryptography.fernet import Fernet, InvalidToken

from config import settings
from store import UserStore, utcnow

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
DRIVE_UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
CALENDAR_EVENTS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"

SCOPE_DRIVE_FILE = "https://www.googleapis.com/auth/drive.file"
SCOPE_CALENDAR = "https://www.googleapis.com/auth/calendar.events"
# Full Drive (restricted scope): find, read and edit the user's own files, not only Sabi's.
# Requested incrementally, the first time the user asks about their files.
SCOPE_DRIVE = "https://www.googleapis.com/auth/drive"
DRIVE_FILES = "https://www.googleapis.com/drive/v3/files"
DOCS_API = "https://docs.googleapis.com/v1/documents"
BASE_SCOPES = ["openid", "email", SCOPE_DRIVE_FILE]

_STATE_AUD = "sabi-google-oauth"
_http = httpx.AsyncClient(timeout=30)
_access_cache: dict[str, tuple[str, float]] = {}  # uid -> (access_token, expires_at)


class GoogleError(Exception):
    """User-facing failure. `needs` tells the app which action fixes it ("google", "google_calendar")."""

    def __init__(self, message: str, needs: str | None = None):
        super().__init__(message)
        self.needs = needs


# ---------------------------------------------------------------- token encryption


def _fernet() -> Fernet:
    return Fernet(settings.token_encryption_key.encode())


def encrypt(token: str) -> str:
    return _fernet().encrypt(token.encode()).decode()


def decrypt(blob: str) -> str:
    try:
        return _fernet().decrypt(blob.encode()).decode()
    except InvalidToken as exc:
        raise GoogleError("Your Google connection needs to be set up again.", needs="google") from exc


# ---------------------------------------------------------------- OAuth flow


def _redirect_uri() -> str:
    return f"{settings.public_api_url}/api/integrations/google/callback"


def auth_url(uid: str, *, calendar: bool, return_to: str, already: list[str] | None = None, drive: bool = False) -> str:
    if not settings.google_enabled:
        raise GoogleError("Google isn't set up on this server yet.")
    scopes = sorted(set(BASE_SCOPES + (already or []) + ([SCOPE_CALENDAR] if calendar else []) + ([SCOPE_DRIVE] if drive else [])))
    state = jwt.encode(
        {"sub": uid, "rt": return_to, "aud": _STATE_AUD, "exp": int(time.time()) + 600, "n": uuid.uuid4().hex},
        settings.session_signing_key,
        algorithm="HS256",
    )
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": _redirect_uri(),
        "response_type": "code",
        "scope": " ".join(scopes),
        "access_type": "offline",  # we need a refresh token
        "include_granted_scopes": "true",  # incremental auth: keep earlier grants
        "prompt": "consent",  # guarantees a refresh token even on re-connect
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def verify_state(state: str) -> tuple[str, str]:
    """Returns (uid, return_to). Raises GoogleError if tampered with or expired."""
    try:
        claims = jwt.decode(state, settings.session_signing_key, algorithms=["HS256"], audience=_STATE_AUD)
    except jwt.InvalidTokenError as exc:
        raise GoogleError("This Google sign-in link has expired. Please try connecting again.") from exc
    rt = claims.get("rt") or "/library"
    if not rt.startswith("/") or rt.startswith("//"):  # open-redirect guard: app paths only
        rt = "/library"
    return claims["sub"], rt


async def exchange_code(uid: str, code: str) -> dict[str, Any]:
    resp = await _http.post(TOKEN_URL, data={
        "code": code,
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret,
        "redirect_uri": _redirect_uri(),
        "grant_type": "authorization_code",
    })
    if resp.status_code != 200:
        raise GoogleError(f"Google sign-in failed ({resp.status_code}).")
    tok = resp.json()
    store = UserStore(uid)
    ref = store.col("integrations").document("google")
    existing = (await ref.get()).to_dict() or {}
    refresh = tok.get("refresh_token")
    if not refresh and not existing.get("refreshToken"):
        raise GoogleError("Google didn't grant offline access. Please try connecting again.")
    email = _email_from_id_token(tok.get("id_token"))
    doc = {
        "scopes": sorted(set(tok.get("scope", "").split())),
        "email": email or existing.get("email"),
        "connectedAt": existing.get("connectedAt") or utcnow(),
        "updatedAt": utcnow(),
    }
    if refresh:
        doc["refreshToken"] = encrypt(refresh)
    await ref.set(doc, merge=True)
    _access_cache[uid] = (tok["access_token"], time.time() + int(tok.get("expires_in", 3600)) - 60)
    return {"email": doc["email"], "scopes": doc["scopes"]}


def _email_from_id_token(id_token: str | None) -> str | None:
    if not id_token:
        return None
    # Straight from Google's token endpoint over TLS, so the signature check adds nothing here.
    try:
        return jwt.decode(id_token, options={"verify_signature": False}).get("email")
    except jwt.InvalidTokenError:
        return None


async def status(uid: str) -> dict[str, Any]:
    snap = await UserStore(uid).col("integrations").document("google").get()
    d = snap.to_dict() or {}
    scopes = d.get("scopes", [])
    return {
        "available": settings.google_enabled,
        "connected": bool(d.get("refreshToken")),
        "email": d.get("email"),
        "calendar": SCOPE_CALENDAR in scopes,
        "drive": SCOPE_DRIVE in scopes,
        "scopes": scopes,
    }


async def disconnect(uid: str) -> None:
    ref = UserStore(uid).col("integrations").document("google")
    d = (await ref.get()).to_dict() or {}
    if d.get("refreshToken"):
        try:
            await _http.post(REVOKE_URL, data={"token": decrypt(d["refreshToken"])})
        except Exception:  # noqa: BLE001 - revoke is best-effort; we delete our copy regardless
            pass
    _access_cache.pop(uid, None)
    await ref.delete()


async def access_token(uid: str, need_scope: str = SCOPE_DRIVE_FILE) -> str:
    snap = await UserStore(uid).col("integrations").document("google").get()
    d = snap.to_dict() or {}
    if not d.get("refreshToken"):
        raise GoogleError("Connect your Google account first so I can create that for you.", needs="google")
    granted = d.get("scopes", [])
    # Full Drive covers drive.file (files Sabi made) as well.
    if need_scope not in granted and not (need_scope == SCOPE_DRIVE_FILE and SCOPE_DRIVE in granted):
        if need_scope == SCOPE_CALENDAR:
            raise GoogleError("I need permission for your Google Calendar first.", needs="google_calendar")
        if need_scope == SCOPE_DRIVE:
            raise GoogleError("I need permission to open your Google Drive files first.", needs="google_drive")
        raise GoogleError("Connect your Google account first so I can do that.", needs="google")
    cached = _access_cache.get(uid)
    if cached and cached[1] > time.time():
        return cached[0]
    resp = await _http.post(TOKEN_URL, data={
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret,
        "refresh_token": decrypt(d["refreshToken"]),
        "grant_type": "refresh_token",
    })
    if resp.status_code != 200:
        if resp.status_code in (400, 401) and "invalid_grant" in resp.text:
            raise GoogleError("Your Google connection expired or was removed. Please reconnect.", needs="google")
        raise GoogleError(f"Google is not responding right now ({resp.status_code}). Try again shortly.")
    tok = resp.json()
    _access_cache[uid] = (tok["access_token"], time.time() + int(tok.get("expires_in", 3600)) - 60)
    return tok["access_token"]


# ---------------------------------------------------------------- Drive / Sheets / Calendar


@dataclass
class DriveFile:
    id: str
    url: str
    name: str


GOOGLE_MIME = {
    "doc": "application/vnd.google-apps.document",
    "sheet": "application/vnd.google-apps.spreadsheet",
    "slides": "application/vnd.google-apps.presentation",
}


async def upload_converted(token: str, *, name: str, kind: str, content: bytes, source_mime: str) -> DriveFile:
    """Multipart upload with conversion to a native Google file (HTML→Doc, CSV→Sheet, PPTX→Slides)."""
    boundary = f"sabi-{uuid.uuid4().hex}"
    meta = json.dumps({"name": name, "mimeType": GOOGLE_MIME[kind]}).encode()
    body = b"".join([
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode(), meta,
        f"\r\n--{boundary}\r\nContent-Type: {source_mime}\r\n\r\n".encode(), content,
        f"\r\n--{boundary}--\r\n".encode(),
    ])
    resp = await _http.post(
        DRIVE_UPLOAD,
        params={"uploadType": "multipart", "fields": "id,name,webViewLink"},
        headers={"Authorization": f"Bearer {token}", "Content-Type": f"multipart/related; boundary={boundary}"},
        content=body,
    )
    _raise_for_google(resp, "Google Drive")
    d = resp.json()
    return DriveFile(id=d["id"], url=d.get("webViewLink") or _fallback_url(kind, d["id"]), name=d.get("name", name))


def _fallback_url(kind: str, file_id: str) -> str:
    path = {"doc": "document", "sheet": "spreadsheets", "slides": "presentation"}[kind]
    return f"https://docs.google.com/{path}/d/{file_id}/edit"


async def style_sheet_header(token: str, spreadsheet_id: str, n_cols: int) -> None:
    """Bold + shade + freeze the header row and auto-size columns (best effort)."""
    headers = {"Authorization": f"Bearer {token}"}
    meta = await _http.get(f"{SHEETS_API}/{spreadsheet_id}", params={"fields": "sheets.properties.sheetId"}, headers=headers)
    if meta.status_code != 200:
        return
    sheet_id = meta.json()["sheets"][0]["properties"]["sheetId"]
    requests = [
        {"repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
            "cell": {"userEnteredFormat": {"textFormat": {"bold": True}, "backgroundColor": {"red": 0.91, "green": 0.96, "blue": 0.93}}},
            "fields": "userEnteredFormat(textFormat,backgroundColor)",
        }},
        {"updateSheetProperties": {"properties": {"sheetId": sheet_id, "gridProperties": {"frozenRowCount": 1}},
                                   "fields": "gridProperties.frozenRowCount"}},
        {"autoResizeDimensions": {"dimensions": {"sheetId": sheet_id, "dimension": "COLUMNS", "startIndex": 0, "endIndex": n_cols}}},
    ]
    await _http.post(f"{SHEETS_API}/{spreadsheet_id}:batchUpdate", headers=headers, json={"requests": requests})


async def create_event(token: str, *, title: str, start: str, end: str, description: str | None,
                       reminder_minutes: int | None, tz: str) -> dict[str, Any]:
    body: dict[str, Any] = {
        "summary": title,
        "start": {"dateTime": start, "timeZone": tz},
        "end": {"dateTime": end, "timeZone": tz},
    }
    if description:
        body["description"] = description
    if reminder_minutes is not None:
        body["reminders"] = {"useDefault": False, "overrides": [{"method": "popup", "minutes": reminder_minutes}]}
    resp = await _http.post(CALENDAR_EVENTS, headers={"Authorization": f"Bearer {token}"}, json=body)
    _raise_for_google(resp, "Google Calendar")
    d = resp.json()
    return {"id": d["id"], "url": d.get("htmlLink")}


def _raise_for_google(resp: httpx.Response, service: str) -> None:
    if resp.status_code < 400:
        return
    if resp.status_code == 401:
        raise GoogleError("Your Google connection expired. Please reconnect.", needs="google")
    if resp.status_code == 403:
        raise GoogleError(f"{service} refused the request (permission or quota). Please reconnect Google.", needs="google")
    raise GoogleError(f"{service} had a problem ({resp.status_code}). Try again shortly.")


# ---------------------------------------------------------------- the user's own files (full Drive)

READABLE = {
    "application/vnd.google-apps.document": "doc",
    "application/vnd.google-apps.spreadsheet": "sheet",
    "application/vnd.google-apps.presentation": "slides",
    "text/plain": "text", "text/markdown": "text", "text/csv": "text",
}


def _drive_query(text: str) -> str:
    q = text.replace("\\", "\\\\").replace("'", "\\'")
    return f"(name contains '{q}' or fullText contains '{q}') and trashed = false"


async def search_files(token: str, text: str, limit: int = 8) -> list[dict[str, Any]]:
    resp = await _http.get(DRIVE_FILES, headers={"Authorization": f"Bearer {token}"}, params={
        "q": _drive_query(text), "pageSize": limit, "spaces": "drive",
        "fields": "files(id,name,mimeType,modifiedTime,webViewLink,owners(displayName))",
        "supportsAllDrives": "true", "includeItemsFromAllDrives": "true",
    })
    _raise_for_google(resp, "Google Drive")
    out = []
    for f in resp.json().get("files", []):
        out.append({"file_id": f["id"], "name": f.get("name"), "kind": READABLE.get(f.get("mimeType"), "other"),
                    "modified": f.get("modifiedTime"), "url": f.get("webViewLink"),
                    "owner": ((f.get("owners") or [{}])[0]).get("displayName")})
    return out


async def file_meta(token: str, file_id: str) -> dict[str, Any]:
    resp = await _http.get(f"{DRIVE_FILES}/{file_id}", headers={"Authorization": f"Bearer {token}"},
                           params={"fields": "id,name,mimeType,webViewLink,modifiedTime,capabilities(canEdit)",
                                   "supportsAllDrives": "true"})
    if resp.status_code == 404:
        raise GoogleError("I couldn't find that file in your Drive (it may have been deleted or not shared with you).")
    _raise_for_google(resp, "Google Drive")
    return resp.json()


async def read_text(token: str, meta: dict[str, Any], max_chars: int) -> str:
    """Plain text of a Doc/Slides/text file, or CSV-ish text of every tab of a Sheet."""
    h = {"Authorization": f"Bearer {token}"}
    kind = READABLE.get(meta.get("mimeType"))
    if kind == "sheet":
        info = await _http.get(f"{SHEETS_API}/{meta['id']}", headers=h, params={"fields": "sheets.properties(title)"})
        _raise_for_google(info, "Google Sheets")
        parts = []
        for sh in info.json().get("sheets", [])[:5]:
            title = sh["properties"]["title"]
            v = await _http.get(f"{SHEETS_API}/{meta['id']}/values/{_a1(title)}", headers=h)
            _raise_for_google(v, "Google Sheets")
            rows = v.json().get("values", [])
            parts.append(f"## Tab: {title} ({len(rows)} rows)\n" + "\n".join(" | ".join(map(str, r)) for r in rows[:400]))
        text = "\n\n".join(parts)
    elif kind in ("doc", "slides"):
        r = await _http.get(f"{DRIVE_FILES}/{meta['id']}/export", headers=h, params={"mimeType": "text/plain"})
        _raise_for_google(r, "Google Drive")
        text = r.text
    elif kind == "text":
        r = await _http.get(f"{DRIVE_FILES}/{meta['id']}", headers=h, params={"alt": "media"})
        _raise_for_google(r, "Google Drive")
        text = r.text
    else:
        raise GoogleError("I can read Google Docs, Sheets, Slides and text files for now, not this file type.")
    return text if len(text) <= max_chars else text[:max_chars] + "\n…(truncated)"


def _a1(tab: str) -> str:
    return "'" + tab.replace("'", "''") + "'"


async def doc_append(token: str, doc_id: str, text: str) -> None:
    h = {"Authorization": f"Bearer {token}"}
    r = await _http.post(f"{DOCS_API}/{doc_id}:batchUpdate", headers=h, json={"requests": [
        {"insertText": {"endOfSegmentLocation": {}, "text": "\n" + text}}]})
    _raise_for_google(r, "Google Docs")


async def doc_replace(token: str, doc_id: str, find: str, replace: str) -> int:
    h = {"Authorization": f"Bearer {token}"}
    r = await _http.post(f"{DOCS_API}/{doc_id}:batchUpdate", headers=h, json={"requests": [
        {"replaceAllText": {"containsText": {"text": find, "matchCase": False}, "replaceText": replace}}]})
    _raise_for_google(r, "Google Docs")
    replies = r.json().get("replies") or [{}]
    return int((replies[0].get("replaceAllText") or {}).get("occurrencesChanged", 0))


async def doc_rewrite(token: str, doc_id: str, html: bytes) -> None:
    """Replace the whole document (same file id and link; Drive keeps the old version in history)."""
    r = await _http.patch(f"https://www.googleapis.com/upload/drive/v3/files/{doc_id}",
                          params={"uploadType": "media", "supportsAllDrives": "true"},
                          headers={"Authorization": f"Bearer {token}", "Content-Type": "text/html"}, content=html)
    _raise_for_google(r, "Google Drive")


async def sheet_append(token: str, sheet_id: str, tab: str | None, rows: list[list[Any]]) -> int:
    h = {"Authorization": f"Bearer {token}"}
    rng = _a1(tab) if tab else "A1"
    r = await _http.post(f"{SHEETS_API}/{sheet_id}/values/{rng}:append", headers=h,
                         params={"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"}, json={"values": rows})
    _raise_for_google(r, "Google Sheets")
    return int(((r.json().get("updates") or {}).get("updatedRows")) or len(rows))


async def sheet_update(token: str, sheet_id: str, a1_range: str, rows: list[list[Any]]) -> int:
    h = {"Authorization": f"Bearer {token}"}
    r = await _http.put(f"{SHEETS_API}/{sheet_id}/values/{a1_range}", headers=h,
                        params={"valueInputOption": "USER_ENTERED"}, json={"values": rows})
    _raise_for_google(r, "Google Sheets")
    return int(r.json().get("updatedCells") or 0)
