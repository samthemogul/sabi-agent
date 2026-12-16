import time

import jwt

from tests.conftest import session_for, tool_headers

ORDER = {"items": [{"name": "jollof rice", "quantity": 2}, {"name": "chicken", "quantity": 1}],
         "delivery_address": "Bariga", "delivery_time": "7pm"}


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
    r = await client.post("/tools/create_order", json=ORDER, headers=tool_headers(tok))
    body = r.json()
    assert r.status_code == 200 and body["ok"], body
    assert body["result"]["summary"] == "2 jollof rice, 1 chicken to Bariga by 7pm"

    from store import UserStore

    rows, _ = await UserStore(alice["uid"]).list("orders")
    assert len(rows) == 1 and rows[0]["chatId"] == "chatA" and rows[0]["status"] == "pending"
    activity, _ = await UserStore(alice["uid"]).list("activity")
    assert activity[0]["tool"] == "create_order" and activity[0]["success"] is True
    assert activity[0]["durationMs"] >= 0


async def test_users_are_isolated(client, alice, bob):
    a, b = await session_for(client, alice), await session_for(client, bob)
    await client.post("/tools/create_order", json=ORDER, headers=tool_headers(a))
    r = await client.post("/tools/list_orders", json={}, headers=tool_headers(b))
    assert r.json()["result"]["count"] == 0
    r = await client.post("/tools/list_orders", json={}, headers=tool_headers(a))
    assert r.json()["result"]["count"] == 1


async def test_tool_auth_rejections(client, alice):
    good = await session_for(client, alice)
    # no session
    assert (await client.post("/tools/list_orders", json={}, headers=tool_headers(None))).status_code == 401
    # wrong shared secret
    assert (await client.post("/tools/list_orders", json={}, headers=tool_headers(good, "nope"))).status_code == 401
    # forged: signed with another key, claims alice
    forged = jwt.encode({"sub": alice["uid"], "chat": "x", "jti": "1", "exp": int(time.time()) + 600,
                         "iss": "sabi-backend", "aud": "sabi-tools"}, "attacker-key-attacker-key-attacker-key", algorithm="HS256")
    assert (await client.post("/tools/list_orders", json={}, headers=tool_headers(forged))).status_code == 401
    # alg=none
    none_tok = jwt.encode({"sub": alice["uid"], "chat": "x", "jti": "1", "exp": int(time.time()) + 600,
                           "iss": "sabi-backend", "aud": "sabi-tools"}, None, algorithm="none")
    assert (await client.post("/tools/list_orders", json={}, headers=tool_headers(none_tok))).status_code == 401
    # expired
    from auth import mint_session

    expired, _ = mint_session(alice["uid"], "c", ttl=-10)
    assert (await client.post("/tools/list_orders", json={}, headers=tool_headers(expired))).status_code == 401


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
        await client.post("/tools/create_order", json={"items": [{"name": f"item{i}", "quantity": 1}]}, headers=tool_headers(tok))
    r = (await client.post("/tools/list_orders", json={}, headers=tool_headers(tok))).json()["result"]
    assert r["count"] == 10 and r["has_more"] is True
    assert r["orders"][0]["summary"] == "1 item13"  # newest first
    from store import UserStore

    page1, cursor = await UserStore(alice["uid"]).list("orders", limit=5)
    page2, _ = await UserStore(alice["uid"]).list("orders", limit=5, after=cursor)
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


async def test_app_order_status_update(client, alice, bob):
    tok = await session_for(client, alice)
    oid = (await client.post("/tools/create_order", json=ORDER, headers=tool_headers(tok))).json()["result"]["order_id"]
    a_hdr = {"authorization": f"Bearer {alice['id_token']}"}
    r = await client.patch(f"/api/orders/{oid}", json={"status": "preparing"}, headers=a_hdr)
    assert r.status_code == 200 and r.json()["status"] == "preparing"
    assert (await client.patch(f"/api/orders/{oid}", json={"status": "eaten"}, headers=a_hdr)).status_code == 400
    # bob can't touch alice's order: it isn't in his namespace
    r = await client.patch(f"/api/orders/{oid}", json={"status": "delivered"}, headers={"authorization": f"Bearer {bob['id_token']}"})
    assert r.status_code == 400 and "not found" in r.json()["detail"]
