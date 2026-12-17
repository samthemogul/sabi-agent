"""Phase 7: rate limits (per-user tools/API, per-IP /api) and the email daily cap."""

import pytest

import ratelimit
from tests.conftest import session_for, tool_headers


def auth(u):
    return {"authorization": f"Bearer {u['id_token']}"}


def test_bucket_refills():
    b = ratelimit.Buckets(rate_per_min=60, burst=2)
    assert b.allow("k")[0] and b.allow("k")[0]
    ok, wait = b.allow("k")
    assert not ok and 0 < wait <= 1.01
    assert b.allow("other")[0]  # keys are independent


async def test_tool_calls_limited_per_user(client, alice, bob, monkeypatch):
    monkeypatch.setattr(ratelimit, "tool_calls", ratelimit.Buckets(rate_per_min=1, burst=3))
    ta, tb = await session_for(client, alice), await session_for(client, bob)
    results = [(await client.post("/tools/list_notes", json={}, headers=tool_headers(ta))).json() for _ in range(4)]
    assert [r["ok"] for r in results] == [True, True, True, False]
    assert "Too many actions" in results[-1]["error"]
    assert (await client.post("/tools/list_notes", json={}, headers=tool_headers(tb))).json()["ok"]  # bob unaffected


async def test_api_limited_per_user_and_ip(client, alice, monkeypatch):
    monkeypatch.setattr(ratelimit, "api_calls", ratelimit.Buckets(rate_per_min=1, burst=2))
    codes = [(await client.get("/api/connectors", headers=auth(alice))).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    r = await client.get("/api/connectors", headers=auth(alice))
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1

    ratelimit.reset_all()
    monkeypatch.setattr(ratelimit, "api_ips", ratelimit.Buckets(rate_per_min=1, burst=1))
    assert (await client.get("/api/me", headers=auth(alice))).status_code == 200
    assert (await client.get("/api/me", headers=auth(alice))).status_code == 429
    assert (await client.get("/health")).status_code == 200  # only /api is IP-limited


async def test_email_daily_cap(client, alice, monkeypatch):
    import respx
    import httpx

    from config import settings

    object.__setattr__(settings, "resend_api_key", "re_test")
    object.__setattr__(settings, "email_daily_limit", 2)
    try:
        with respx.mock(assert_all_called=False) as m:
            m.route(host="test").pass_through()
            m.route(host="127.0.0.1").pass_through()
            m.post("https://api.resend.com/emails").mock(return_value=httpx.Response(200, json={"id": "em_1"}))
            tok = await session_for(client, alice)
            out = [(await client.post("/tools/send_email", json={"to": "ada@example.com", "subject": f"Hi {i}", "body": "Hello"},
                                      headers=tool_headers(tok))).json() for i in range(3)]
        assert [o["ok"] for o in out] == [True, True, False] and "limit of 2 emails" in out[2]["error"]
    finally:
        object.__setattr__(settings, "resend_api_key", "")
        object.__setattr__(settings, "email_daily_limit", 50)
