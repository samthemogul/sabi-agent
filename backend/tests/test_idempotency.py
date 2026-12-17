"""Side-effect tools run once per (chat, tool, args) window; research runs once per chat at a time."""

import asyncio

import httpx
import pytest
import respx

import idempotency
import research
from tests.conftest import session_for, tool_headers


async def test_concurrent_identical_calls_run_once(client, alice):
    tok = await session_for(client, alice, chat_id="c1")
    body = {"text": "Buy 2 bags of rice", "remind_at": None}
    a, b = await asyncio.gather(*(client.post("/tools/save_note", json=body, headers=tool_headers(tok)) for _ in range(2)))
    ra, rb = a.json()["result"], b.json()["result"]
    assert ra["note_id"] == rb["note_id"]  # one note, not two
    assert [bool(r.get("duplicate")) for r in (ra, rb)].count(True) == 1
    notes = (await client.post("/tools/list_notes", json={}, headers=tool_headers(tok))).json()["result"]
    assert notes["count"] == 1

    # Same text with different spacing/case is the same action; a different chat is not.
    again = (await client.post("/tools/save_note", json={"text": "  buy 2 BAGS of rice "}, headers=tool_headers(tok))).json()["result"]
    assert again["duplicate"] is True and "NOT repeated" in again["note"]
    other = await session_for(client, alice, chat_id="c2")
    assert "duplicate" not in (await client.post("/tools/save_note", json=body, headers=tool_headers(other))).json()["result"]


async def test_email_sent_once_and_failure_can_retry(client, alice):
    from config import settings

    object.__setattr__(settings, "resend_api_key", "re_test")
    try:
        with respx.mock(assert_all_called=False) as m:
            m.route(host="test").pass_through()
            m.route(host="127.0.0.1").pass_through()
            route = m.post("https://api.resend.com/emails")
            route.side_effect = [httpx.Response(500, json={"message": "down"}), httpx.Response(200, json={"id": "em_1"})]
            tok = await session_for(client, alice)
            body = {"to": "ada@example.com", "subject": "Hi", "body": "Hello"}
            first = (await client.post("/tools/send_email", json=body, headers=tool_headers(tok))).json()
            assert first["ok"] is False  # provider failed...
            second = (await client.post("/tools/send_email", json=body, headers=tool_headers(tok))).json()
            assert second["ok"] is True and "duplicate" not in second["result"]  # ...so a retry is allowed
            third = (await client.post("/tools/send_email", json=body, headers=tool_headers(tok))).json()
            assert third["result"]["duplicate"] is True and third["result"]["message_id"] == "em_1"
            assert route.call_count == 2  # one failure + one real send; the repeat never hit Resend
    finally:
        object.__setattr__(settings, "resend_api_key", "")


async def test_one_research_job_per_chat(client, alice, monkeypatch):
    async def slow(**_):
        await asyncio.sleep(0.4)
        from types import SimpleNamespace as NS
        return NS(stop_reason="end_turn", content=[NS(type="text", text="done", model_dump=lambda: {})], usage=None)

    monkeypatch.setattr(research, "call_model", slow)
    tok = await session_for(client, alice, chat_id="shop")
    r1 = (await client.post("/tools/research", json={"task": "Delivery time for TiLECC 200Wh to Lagos"}, headers=tool_headers(tok))).json()["result"]
    # The agent re-phrases and calls again while the first is running: same job, not a second one.
    r2 = (await client.post("/tools/research", json={"task": "Check TiLECC power station delivery estimate"}, headers=tool_headers(tok))).json()["result"]
    assert r2["job_id"] == r1["job_id"] and r2["duplicate"] is True and "Do NOT start another" in r2["note"]
    assert "NOT available yet" in r1["note"]  # the agent is told not to report findings early
    await asyncio.sleep(0.8)


def test_key_normalisation():
    k = idempotency.key_for
    assert k("c", "save_note", {"text": "Hello  World"}) == k("c", "save_note", {"text": "hello world", "remind_at": None})
    assert k("c", "save_note", {"text": "a"}) != k("c", "send_sms", {"text": "a"})
