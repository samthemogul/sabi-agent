"""Full-Drive tools: find, read and edit the user's own files (Google mocked with respx)."""

import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

import google_workspace as gw
from tests.conftest import session_for, tool_headers
from tests.test_workspace import _fake_id_token, auth

DOC, SHEET, RO = "doc1234567", "sheet123456", "viewonly123"
META = {
    DOC: {"id": DOC, "name": "Ada CV", "mimeType": "application/vnd.google-apps.document",
          "webViewLink": f"https://docs.google.com/document/d/{DOC}/edit", "capabilities": {"canEdit": True}},
    SHEET: {"id": SHEET, "name": "December sales", "mimeType": "application/vnd.google-apps.spreadsheet",
            "webViewLink": f"https://docs.google.com/spreadsheets/d/{SHEET}/edit", "capabilities": {"canEdit": True}},
    RO: {"id": RO, "name": "Shared policy", "mimeType": "application/vnd.google-apps.document",
         "webViewLink": "https://docs.google.com/document/d/viewonly123/edit", "capabilities": {"canEdit": False}},
}


@pytest.fixture
def drive():
    with respx.mock(assert_all_called=False) as m:
        m.route(host="test").pass_through()
        m.route(host="127.0.0.1").pass_through()
        m.post(gw.TOKEN_URL).mock(return_value=httpx.Response(200, json={
            "access_token": "ya29.access", "expires_in": 3599, "refresh_token": "1//r",
            "scope": f"openid email {gw.SCOPE_DRIVE_FILE} {gw.SCOPE_DRIVE}", "id_token": _fake_id_token("ada@gmail.com")}))
        m.get(gw.DRIVE_FILES).mock(return_value=httpx.Response(200, json={"files": [
            {**META[DOC], "modifiedTime": "2026-12-10T10:00:00Z", "owners": [{"displayName": "Ada"}]}]}))
        for fid, meta in META.items():
            m.get(f"{gw.DRIVE_FILES}/{fid}").mock(return_value=httpx.Response(200, json=meta))
        m.get(f"{gw.DRIVE_FILES}/{DOC}/export").mock(return_value=httpx.Response(200, text="Ada Obi\nExperience\nIntern, Paystack 2025"))
        m.get(f"{gw.SHEETS_API}/{SHEET}").mock(return_value=httpx.Response(200, json={"sheets": [
            {"properties": {"title": "Week 1"}}, {"properties": {"title": "Week 2"}}]}))
        m.get(url__startswith=f"{gw.SHEETS_API}/{SHEET}/values/").mock(
            return_value=httpx.Response(200, json={"values": [["Date", "Item", "Amount"], ["1 Dec", "Rice", "8000"]]}))
        m.post(url__startswith=f"{gw.SHEETS_API}/{SHEET}/values/").mock(return_value=httpx.Response(200, json={"updates": {"updatedRows": 2}}))
        m.put(url__startswith=f"{gw.SHEETS_API}/{SHEET}/values/").mock(return_value=httpx.Response(200, json={"updatedCells": 4}))
        m.post(f"{gw.DOCS_API}/{DOC}:batchUpdate").mock(side_effect=lambda req: httpx.Response(200, json={
            "replies": [{"replaceAllText": {"occurrencesChanged": 0 if b"Nowhere" in req.content else 1}}]}))
        m.patch(f"https://www.googleapis.com/upload/drive/v3/files/{DOC}").mock(return_value=httpx.Response(200, json={"id": DOC}))
        yield m


async def connect(client, user, drive_scope=True):
    r = await client.post("/api/integrations/google/connect", json={"drive": drive_scope, "return_to": "/c/x"}, headers=auth(user))
    url = r.json()["auth_url"]
    if drive_scope:
        assert gw.SCOPE_DRIVE in parse_qs(urlparse(url).query)["scope"][0]
    state = parse_qs(urlparse(url).query)["state"][0]
    await client.get("/api/integrations/google/callback", params={"state": state, "code": "c"})
    gw._access_cache.clear()


async def call(client, tok, tool, body):
    return (await client.post(f"/tools/{tool}", json=body, headers=tool_headers(tok))).json()


async def test_search_and_read(client, alice, drive):
    await connect(client, alice)
    tok = await session_for(client, alice)
    r = await call(client, tok, "search_drive", {"query": "Ada's CV"})
    assert r["ok"] and r["result"]["files"][0] == {"file_id": DOC, "name": "Ada CV", "kind": "doc", "modified": "2026-12-10T10:00:00Z",
                                                   "url": META[DOC]["webViewLink"], "owner": "Ada"}
    q = parse_qs(urlparse(str([c for c in drive.calls if c.request.url.path == "/drive/v3/files"][0].request.url)).query)["q"][0]
    assert "name contains 'ada\\'s cv'" in q.lower() and "trashed = false" in q  # quotes escaped

    doc = (await call(client, tok, "read_drive_file", {"file_id": DOC}))["result"]
    assert doc["content"].startswith("Ada Obi") and doc["can_edit"] is True
    sheet = (await call(client, tok, "read_drive_file", {"file_id": SHEET}))["result"]
    assert "## Tab: Week 1" in sheet["content"] and "## Tab: Week 2" in sheet["content"] and "Rice | 8000" in sheet["content"]
    bad = await call(client, tok, "read_drive_file", {"file_id": "../../etc"})
    assert bad["ok"] is False  # ids are validated


async def test_edit_doc_modes_and_guards(client, alice, drive):
    await connect(client, alice)
    tok = await session_for(client, alice)
    r = await call(client, tok, "edit_doc", {"file_id": DOC, "mode": "append", "text": "Volunteer, Lagos Food Bank 2025"})
    assert r["ok"] and r["result"]["mode"] == "append" and "Version history" in r["result"]["undo"]
    body = json.loads([c for c in drive.calls if c.request.url.path.endswith(":batchUpdate")][-1].request.content)
    assert body["requests"][0]["insertText"]["text"].endswith("Lagos Food Bank 2025")

    r = await call(client, tok, "edit_doc", {"file_id": DOC, "mode": "replace", "find": "Intern, Paystack", "text": "Software Intern, Paystack"})
    assert r["ok"] and r["result"]["occurrences"] == 1
    r = await call(client, tok, "edit_doc", {"file_id": DOC, "mode": "replace", "find": "Nowhere", "text": "x"})
    assert r["ok"] is False and "couldn't find that exact wording" in r["error"]

    r = await call(client, tok, "edit_doc", {"file_id": DOC, "mode": "rewrite", "text": "# Ada Obi\n\n## Experience\n- Paystack"})
    assert r["ok"]
    up = [c for c in drive.calls if c.request.method == "PATCH"][-1].request
    assert up.headers["content-type"] == "text/html" and b"<h2>Experience</h2>" in up.content

    r = await call(client, tok, "edit_doc", {"file_id": RO, "mode": "append", "text": "hi"})
    assert r["ok"] is False and "view access" in r["error"]
    r = await call(client, tok, "edit_doc", {"file_id": SHEET, "mode": "append", "text": "hi"})
    assert r["ok"] is False and "not a Google Doc" in r["error"]


async def test_edit_sheet(client, alice, drive):
    await connect(client, alice)
    tok = await session_for(client, alice)
    r = await call(client, tok, "edit_sheet", {"file_id": SHEET, "mode": "append_rows", "tab": "Week 2", "rows": [["8 Dec", "Beans", 5000], ["9 Dec", "Oil", 3500]]})
    assert r["ok"] and r["result"]["rows_added"] == 2
    req = [c for c in drive.calls if c.request.method == "POST" and "/values/" in c.request.url.path][-1].request
    assert "'Week 2'" in req.url.path.replace("%27", "'") and json.loads(req.content)["values"][1] == ["9 Dec", "Oil", 3500]
    r = await call(client, tok, "edit_sheet", {"file_id": SHEET, "mode": "update_range", "range": "Week 1!C2:C3", "rows": [["9000"], ["=SUM(C2)"]]})
    assert r["ok"] and r["result"]["cells_updated"] == 4
    r = await call(client, tok, "edit_sheet", {"file_id": SHEET, "mode": "update_range", "rows": [["1"]]})
    assert r["ok"] is False and "which cells" in r["error"]


async def test_needs_drive_permission(client, alice, drive):
    drive.post(gw.TOKEN_URL).mock(return_value=httpx.Response(200, json={
        "access_token": "ya29.access", "expires_in": 3599, "refresh_token": "1//r",
        "scope": f"openid email {gw.SCOPE_DRIVE_FILE}", "id_token": _fake_id_token("ada@gmail.com")}))
    await connect(client, alice, drive_scope=False)
    tok = await session_for(client, alice)
    r = await call(client, tok, "search_drive", {"query": "CV"})
    assert r["ok"] is False and r.get("needs") == "google_drive"
    st = (await client.get("/api/integrations/google", headers=auth(alice))).json()
    assert st["connected"] and st["drive"] is False
