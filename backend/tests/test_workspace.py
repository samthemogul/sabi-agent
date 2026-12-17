"""Phase 3: Google Workspace (OAuth, Docs/Sheets/Slides/Calendar), daily digest, SMS.

Google and the SMS provider are mocked with respx; Firestore/Auth are the real emulators.
"""

import io
import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from pptx import Presentation

import builders
import google_workspace as gw
from tests.conftest import session_for, tool_headers


@pytest.fixture
def google():
    """Mock Google endpoints; let the test app and the emulators through."""
    with respx.mock(assert_all_called=False) as m:
        m.route(host="test").pass_through()
        m.route(host="127.0.0.1").pass_through()
        m.post(gw.TOKEN_URL).mock(return_value=httpx.Response(200, json={
            "access_token": "ya29.access", "expires_in": 3599, "refresh_token": "1//refresh-secret",
            "scope": f"openid email {gw.SCOPE_DRIVE_FILE}",
            "id_token": _fake_id_token("alice@gmail.com"),
        }))
        m.post(gw.REVOKE_URL).mock(return_value=httpx.Response(200))
        m.post(gw.DRIVE_UPLOAD).mock(return_value=httpx.Response(200, json={
            "id": "file123", "name": "x", "webViewLink": "https://docs.google.com/document/d/file123/edit"}))
        m.get(url__startswith=gw.SHEETS_API).mock(return_value=httpx.Response(200, json={"sheets": [{"properties": {"sheetId": 0}}]}))
        m.post(url__startswith=gw.SHEETS_API).mock(return_value=httpx.Response(200, json={}))
        m.post(gw.CALENDAR_EVENTS).mock(return_value=httpx.Response(200, json={"id": "ev1", "htmlLink": "https://calendar.google.com/ev1"}))
        yield m


def _fake_id_token(email: str) -> str:
    import jwt

    return jwt.encode({"email": email}, "test-only-key-for-fake-google-id-tokens", algorithm="HS256")


def auth(u):
    return {"authorization": f"Bearer {u['id_token']}"}


async def connect(client, user, google):
    r = await client.post("/api/integrations/google/connect", json={"return_to": "/c/abc"}, headers=auth(user))
    assert r.status_code == 200
    state = parse_qs(urlparse(r.json()["auth_url"]).query)["state"][0]
    cb = await client.get("/api/integrations/google/callback", params={"state": state, "code": "auth-code"})
    gw._access_cache.clear()  # force the refresh path in later calls
    return cb


# ---------------------------------------------------------------- builders


def test_doc_html_keeps_structure():
    html = builders.doc_html("Akara plan", "## Costs\n\n| Item | ₦ |\n|---|---|\n| Beans | 5000 |\n\n- **Fry** daily").decode()
    assert "<h1>Akara plan</h1>" in html and "<h2>Costs</h2>" in html and "<table>" in html and "<strong>Fry</strong>" in html


def test_sheet_csv_pads_rows_and_blocks_formula_injection():
    import csv

    out = builders.sheet_csv(["Item", "Qty", "Note"], [["Beans", 2], ["=HYPERLINK(\"http://evil\")", "-1", "@cmd"], ["-5"]]).decode()
    rows = list(csv.reader(io.StringIO(out)))
    assert rows[1] == ["Beans", "2", ""]
    assert rows[2] == ["'=HYPERLINK(\"http://evil\")", "-1", "'@cmd"]  # formula + @ neutralised, negative number kept
    assert rows[3] == ["-5", "", ""]


def test_slides_pptx_builds_title_plus_content_slides():
    data = builders.slides_pptx("Zobo on campus", [{"title": "Why", "bullets": ["Cheap", "Cold"], "notes": "Say hi"},
                                                   {"title": "Costs", "bullets": []}], subtitle="Pitch")
    prs = Presentation(io.BytesIO(data))
    assert len(prs.slides) == 3
    assert prs.slides[1].shapes.title.text == "Why"
    assert prs.slides[1].notes_slide.notes_text_frame.text == "Say hi"


# ---------------------------------------------------------------- OAuth


def test_token_encryption_roundtrip_and_tamper():
    blob = gw.encrypt("1//secret")
    assert "secret" not in blob and gw.decrypt(blob) == "1//secret"
    with pytest.raises(gw.GoogleError):
        gw.decrypt(blob[:-4] + "AAAA")


def test_state_is_signed_and_return_path_is_safe():
    url = gw.auth_url("uid1", calendar=True, return_to="//evil.com")
    q = parse_qs(urlparse(url).query)
    assert gw.SCOPE_CALENDAR in q["scope"][0] and q["access_type"] == ["offline"]
    uid, rt = gw.verify_state(q["state"][0])
    assert uid == "uid1" and rt == "/library"  # protocol-relative redirect rejected
    with pytest.raises(gw.GoogleError):
        gw.verify_state(q["state"][0][:-3] + "abc")


async def test_connect_flow_stores_encrypted_token(client, alice, google):
    assert (await client.post("/api/integrations/google/connect", json={})).status_code == 401
    cb = await connect(client, alice, google)
    assert cb.status_code == 303 and cb.headers["location"] == "http://app.test/c/abc?google=connected"

    st = (await client.get("/api/integrations/google", headers=auth(alice))).json()
    assert st["connected"] and st["email"] == "alice@gmail.com" and st["calendar"] is False

    from store import UserStore

    raw = (await UserStore(alice["uid"]).col("integrations").document("google").get()).to_dict()
    assert raw["refreshToken"] != "1//refresh-secret" and gw.decrypt(raw["refreshToken"]) == "1//refresh-secret"


async def test_callback_rejects_forged_state_and_handles_cancel(client, alice, google):
    r = await client.get("/api/integrations/google/callback", params={"state": "forged", "code": "x"})
    assert r.headers["location"].endswith("google=expired")
    state = gw.verify_state  # noqa: F841
    good = parse_qs(urlparse(gw.auth_url(alice["uid"], calendar=False, return_to="/library")).query)["state"][0]
    r = await client.get("/api/integrations/google/callback", params={"state": good, "error": "access_denied"})
    assert r.headers["location"] == "http://app.test/library?google=cancelled"


# ---------------------------------------------------------------- tools


async def test_tools_need_google_until_connected(client, alice, google):
    tok = await session_for(client, alice)
    r = (await client.post("/tools/create_doc", json={"title": "Plan", "content_markdown": "# Hi"}, headers=tool_headers(tok))).json()
    assert r["ok"] is False and r["needs"] == "google"


async def test_create_doc_uploads_converted_html_and_records_in_library(client, alice, google):
    await connect(client, alice, google)
    tok = await session_for(client, alice, "chatD")
    r = (await client.post("/tools/create_doc", json={"title": "Akara business plan", "content_markdown": "## Summary\nSell akara at Yaba."},
                           headers=tool_headers(tok))).json()
    assert r["ok"], r
    assert r["result"]["url"].startswith("https://docs.google.com/") and r["result"]["kind"] == "doc"

    upload = [c for c in google.calls if c.request.url.path.startswith("/upload/drive")][-1].request
    body = upload.content
    assert b'"mimeType": "application/vnd.google-apps.document"' in body and b"<h2>Summary</h2>" in body
    assert upload.headers["authorization"] == "Bearer ya29.access"

    from store import UserStore

    docs, _ = await UserStore(alice["uid"]).list("docs")
    assert docs[0]["title"] == "Akara business plan" and docs[0]["chatId"] == "chatD" and docs[0]["summary"] == "Summary"


async def test_create_sheet_and_slides(client, alice, google):
    await connect(client, alice, google)
    tok = await session_for(client, alice)
    r = (await client.post("/tools/create_sheet", json={"title": "Budget", "columns": ["Item", "Cost"], "rows": [["Beans", "5000"]]},
                           headers=tool_headers(tok))).json()
    assert r["ok"] and r["result"]["rows"] == 1
    assert any(c.request.url.path.endswith(":batchUpdate") for c in google.calls)  # header styled
    r = (await client.post("/tools/create_slides", json={"title": "Pitch", "slides": [{"title": "Why", "bullets": ["a"]}]},
                           headers=tool_headers(tok))).json()
    assert r["ok"] and r["result"]["slides"] == 2


async def test_calendar_needs_its_own_consent(client, alice, google):
    await connect(client, alice, google)
    tok = await session_for(client, alice)
    r = (await client.post("/tools/create_calendar_event", json={"title": "Meeting", "start": "2026-12-18T15:00:00+01:00"},
                           headers=tool_headers(tok))).json()
    assert r["ok"] is False and r["needs"] == "google_calendar"
    # connect asks for calendar incrementally and keeps the existing scopes
    url = (await client.post("/api/integrations/google/connect", json={"calendar": True}, headers=auth(alice))).json()["auth_url"]
    scope = parse_qs(urlparse(url).query)["scope"][0]
    assert gw.SCOPE_CALENDAR in scope and gw.SCOPE_DRIVE_FILE in scope


async def test_revoked_google_access_is_reported(client, alice, google):
    await connect(client, alice, google)
    google.post(gw.TOKEN_URL).mock(return_value=httpx.Response(400, json={"error": "invalid_grant"}))
    tok = await session_for(client, alice)
    r = (await client.post("/tools/create_doc", json={"title": "x", "content_markdown": "y"}, headers=tool_headers(tok))).json()
    assert r["ok"] is False and r["needs"] == "google" and "reconnect" in r["error"]


async def test_disconnect_revokes_and_forgets(client, alice, google):
    await connect(client, alice, google)
    assert (await client.delete("/api/integrations/google", headers=auth(alice))).status_code == 200
    assert any(c.request.url == gw.REVOKE_URL for c in google.calls)
    assert (await client.get("/api/integrations/google", headers=auth(alice))).json()["connected"] is False


# ---------------------------------------------------------------- digest


async def test_end_of_day_digest(client, alice, google):
    tok = await session_for(client, alice)
    lagos = ZoneInfo("Africa/Lagos")
    now = datetime.now(lagos)
    later_today = (now + timedelta(minutes=5)).replace(second=0, microsecond=0)
    if later_today.date() != now.date():  # just before midnight: use an earlier time today
        later_today = now - timedelta(minutes=5)
    tomorrow = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    H = tool_headers(tok)
    await client.post("/tools/save_note", json={"text": "Supervisor meeting", "remind_at": later_today.isoformat()}, headers=H)
    await client.post("/tools/save_note", json={"text": "Pay rent", "remind_at": tomorrow.isoformat()}, headers=H)
    await client.post("/tools/save_note", json={"text": "Buy pepper"}, headers=H)
    await client.post("/tools/track_application", json={"company": "Paystack", "role": "Intern"}, headers=H)

    r = (await client.post("/tools/end_of_day_report", json={}, headers=H)).json()
    assert r["ok"], r
    d = r["result"]["digest"]
    assert d["date"] == now.date().isoformat()
    assert [x["text"] for x in d["reminders_today"]] == ["Supervisor meeting"]
    assert [x["text"] for x in d["reminders_tomorrow"]] == ["Pay rent"]
    assert d["notes_saved"] == ["Buy pepper"]
    assert d["applications"] == [{"company": "Paystack", "status": "Applied"}]
    assert d["still_open"] == ["Supervisor meeting"]

    # save as doc without Google: digest still returned, doc part flagged
    r = (await client.post("/tools/end_of_day_report", json={"save_as_doc": True}, headers=H)).json()
    assert r["ok"] and r["result"]["needs"] == "google" and "digest" in r["result"]


# ---------------------------------------------------------------- SMS


def test_phone_normalisation():
    from tools import normalize_phone

    assert normalize_phone("0803 123 4567") == "+2348031234567"
    assert normalize_phone("234-803-123-4567") == "+2348031234567"
    assert normalize_phone("+44 7700 900123") == "+447700900123"
    with pytest.raises(ValueError):
        normalize_phone("12345")


async def test_send_sms_via_termii_with_daily_cap(client, alice):
    with respx.mock(assert_all_called=False) as m:
        m.route(host="test").pass_through()
        m.route(host="127.0.0.1").pass_through()
        route = m.post("https://v3.api.termii.com/api/sms/send").mock(
            return_value=httpx.Response(200, json={"message_id": "9122821270554876574", "message": "Successfully Sent"}))
        tok = await session_for(client, alice)
        for i in range(3):  # distinct messages: identical ones are deduplicated (idempotency)
            r = (await client.post("/tools/send_sms", json={"to": "0803 123 4567", "message": f"I go reach {5 + i}pm"},
                                   headers=tool_headers(tok))).json()
            assert r["ok"] and r["result"]["to"] == "+2348031234567", r
        sent = json.loads(route.calls[0].request.content)
        assert sent["to"] == "2348031234567" and sent["from"] == "Sabi" and sent["channel"] == "dnd"
        r = (await client.post("/tools/send_sms", json={"to": "08031234567", "message": "one more"}, headers=tool_headers(tok))).json()
        assert r["ok"] is False and "limit" in r["error"] and route.call_count == 3


async def test_sms_provider_failure_is_honest(client, alice):
    with respx.mock(assert_all_called=False) as m:
        m.route(host="test").pass_through()
        m.route(host="127.0.0.1").pass_through()
        m.post("https://v3.api.termii.com/api/sms/send").mock(return_value=httpx.Response(400, json={"message": "Insufficient balance"}))
        tok = await session_for(client, alice)
        r = (await client.post("/tools/send_sms", json={"to": "08031234567", "message": "hi"}, headers=tool_headers(tok))).json()
        assert r["ok"] is False and "Insufficient balance" in r["error"]


async def test_connectors_status(client, alice, google):
    assert (await client.get("/api/connectors")).status_code == 401
    c = (await client.get("/api/connectors", headers=auth(alice))).json()
    assert c["google"]["available"] and not c["google"]["connected"]
    assert c["sms"] == {"available": True, "provider": "termii", "daily_limit": 3}
    assert c["email"]["available"] is False  # tests run with email unconfigured
    await connect(client, alice, google)
    assert (await client.get("/api/connectors", headers=auth(alice))).json()["google"]["connected"] is True
