import time

import jwt

from tests.conftest import session_for, tool_headers

NOTE = {"text": "Supervisor meeting", "remind_at": "2026-12-18T15:00:00+01:00"}


async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200 and r.json()["emulators"] is True


async def test_me_requires_sign_in(client, alice):
    assert (await client.get("/api/me")).status_code == 401
    assert (await client.get("/api/me", headers={"authorization": "Bearer garbage"})).status_code == 401
    r = await client.get("/api/me", headers={"authorization": f"Bearer {alice['id_token']}"})
    assert r.status_code == 200 and r.json()["uid"] == alice["uid"]


async def test_session_requires_sign_in(client):
    assert (await client.post("/api/sessions", json={"chat_id": "c1"})).status_code == 401


async def test_tool_call_writes_to_callers_data(client, alice):
    tok = await session_for(client, alice, "chatA")
    r = await client.post("/tools/save_note", json=NOTE, headers=tool_headers(tok))
    body = r.json()
    assert r.status_code == 200 and body["ok"], body
    assert body["result"]["text"] == "Supervisor meeting"

    from store import UserStore

    rows, _ = await UserStore(alice["uid"]).list("notes")
    assert len(rows) == 1 and rows[0]["chatId"] == "chatA" and rows[0]["done"] is False
    activity, _ = await UserStore(alice["uid"]).list("activity")
    assert activity[0]["tool"] == "save_note" and activity[0]["success"] is True
    assert activity[0]["durationMs"] >= 0


async def test_orders_are_gone(client, alice):
    """Sabi doesn't place orders: the tool no longer exists on any transport."""
    tok = await session_for(client, alice)
    r = (await client.post("/tools/create_order", json={"items": [{"name": "x", "quantity": 1}]}, headers=tool_headers(tok))).json()
    assert r == {"ok": False, "error": "Unknown tool: create_order"}
    names = {t["name"] for t in (await client.get("/tools")).json()}
    assert not {"create_order", "list_orders"} & names


async def test_users_are_isolated(client, alice, bob):
    a, b = await session_for(client, alice), await session_for(client, bob)
    await client.post("/tools/save_note", json=NOTE, headers=tool_headers(a))
    r = await client.post("/tools/list_notes", json={}, headers=tool_headers(b))
    assert r.json()["result"]["count"] == 0
    r = await client.post("/tools/list_notes", json={}, headers=tool_headers(a))
    assert r.json()["result"]["count"] == 1


async def test_tool_auth_rejections(client, alice):
    good = await session_for(client, alice)
    # no session
    assert (await client.post("/tools/list_notes", json={}, headers=tool_headers(None))).status_code == 401
    # wrong shared secret
    assert (await client.post("/tools/list_notes", json={}, headers=tool_headers(good, "nope"))).status_code == 401
    # forged: signed with another key, claims alice
    forged = jwt.encode({"sub": alice["uid"], "chat": "x", "jti": "1", "exp": int(time.time()) + 600,
                         "iss": "sabi-backend", "aud": "sabi-tools"}, "attacker-key-attacker-key-attacker-key", algorithm="HS256")
    assert (await client.post("/tools/list_notes", json={}, headers=tool_headers(forged))).status_code == 401
    # alg=none
    none_tok = jwt.encode({"sub": alice["uid"], "chat": "x", "jti": "1", "exp": int(time.time()) + 600,
                           "iss": "sabi-backend", "aud": "sabi-tools"}, None, algorithm="none")
    assert (await client.post("/tools/list_notes", json={}, headers=tool_headers(none_tok))).status_code == 401
    # expired
    from auth import mint_session

    expired, _ = mint_session(alice["uid"], "c", ttl=-10)
    assert (await client.post("/tools/list_notes", json={}, headers=tool_headers(expired))).status_code == 401


async def test_validation_failure_is_reported_and_logged(client, alice):
    tok = await session_for(client, alice)
    r = await client.post("/tools/send_email", json={"to": "not-an-email", "subject": "x", "body": "y"},
                          headers=tool_headers(tok))
    assert r.status_code == 200 and r.json()["ok"] is False and "valid email" in r.json()["error"]
    from store import UserStore

    activity, _ = await UserStore(alice["uid"]).list("activity")
    assert activity[0]["success"] is False and "valid email" in activity[0]["error"]


async def test_email_not_configured_fails_honestly(client, alice):
    tok = await session_for(client, alice)
    r = await client.post("/tools/send_email", json={"to": "a@b.com", "subject": "x", "body": "y"}, headers=tool_headers(tok))
    assert r.json() == {"ok": False, "error": "Email is not configured on the server (set RESEND_API_KEY or SMTP_*)"}


async def test_lists_are_bounded_and_paginated(client, alice):
    tok = await session_for(client, alice)
    for i in range(14):
        await client.post("/tools/save_note", json={"text": f"note {i}"}, headers=tool_headers(tok))
    r = (await client.post("/tools/list_notes", json={}, headers=tool_headers(tok))).json()["result"]
    assert r["count"] == 10 and r["has_more"] is True
    assert r["notes"][0]["text"] == "note 13"  # newest first
    from store import UserStore

    page1, cursor = await UserStore(alice["uid"]).list("notes", limit=5)
    page2, _ = await UserStore(alice["uid"]).list("notes", limit=5, after=cursor)
    assert cursor and not ({o["id"] for o in page1} & {o["id"] for o in page2})


async def test_application_lookup_is_case_and_space_insensitive(client, alice):
    tok = await session_for(client, alice)
    await client.post("/tools/track_application", json={"company": "ElevenLabs", "role": "Full-Stack Engineer"}, headers=tool_headers(tok))
    r = (await client.post("/tools/update_application_status", json={"company": "eleven labs", "status": "Interview"},
                           headers=tool_headers(tok))).json()
    assert r["ok"] and r["result"]["application"]["status"] == "Interview"
    r = (await client.post("/tools/update_application_status", json={"company": "Paystack", "status": "Offer"},
                           headers=tool_headers(tok))).json()
    assert r["ok"] is False and "No application found" in r["error"]


async def test_library_edit_and_delete(client, alice, bob):
    tok = await session_for(client, alice)
    nid = (await client.post("/tools/save_note", json=NOTE, headers=tool_headers(tok))).json()["result"]["note_id"]
    aid = (await client.post("/tools/track_application", json={"company": "Paystack"}, headers=tool_headers(tok))).json()["result"]["application_id"]
    a_hdr = {"authorization": f"Bearer {alice['id_token']}"}

    r = await client.patch(f"/api/library/notes/{nid}", json={"done": True}, headers=a_hdr)
    assert r.status_code == 200 and r.json()["done"] is True
    r = await client.patch(f"/api/library/applications/{aid}", json={"status": "Interview"}, headers=a_hdr)
    assert r.status_code == 200 and r.json()["status"] == "Interview"

    # only allow-listed fields/types, only Library collections
    assert (await client.patch(f"/api/library/notes/{nid}", json={"text": "rewritten"}, headers=a_hdr)).status_code == 400
    assert (await client.patch(f"/api/library/notes/{nid}", json={"done": "yes"}, headers=a_hdr)).status_code == 400
    assert (await client.patch(f"/api/library/activity/{nid}", json={"success": True}, headers=a_hdr)).status_code == 404
    assert (await client.patch(f"/api/library/notes/{nid}", json={"done": True})).status_code == 401

    # bob can't edit alice's item: it isn't in his namespace
    r = await client.patch(f"/api/library/notes/{nid}", json={"done": False}, headers={"authorization": f"Bearer {bob['id_token']}"})
    assert r.status_code == 400 and "not found" in r.json()["detail"]

    assert (await client.delete(f"/api/library/notes/{nid}", headers=a_hdr)).status_code == 200
    from store import UserStore

    assert await UserStore(alice["uid"]).get("notes", nid) is None
    assert (await client.delete(f"/api/library/activity/{nid}", headers=a_hdr)).status_code == 404
