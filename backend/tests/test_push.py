"""Phase 6: web push for reminders (VAPID). The push service call (push._webpush) is faked."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

import push
from store import client as fs
from tests.conftest import session_for, tool_headers

SUB = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc123", "keys": {"p256dh": "BPk3", "auth": "q1w2"}}


def auth(u):
    return {"authorization": f"Bearer {u['id_token']}"}


@pytest.fixture
def sent(monkeypatch):
    calls = []

    def fake(sub, payload):
        calls.append((sub["endpoint"], payload))

    monkeypatch.setattr(push, "_webpush", fake)
    return calls


async def test_subscribe_and_test_push(client, alice, bob, sent):
    cfg = (await client.get("/api/push/config", headers=auth(alice))).json()
    assert cfg == {"available": True, "public_key": "BTest-public-key"}
    assert (await client.post("/api/push/subscribe", json={"endpoint": "http://evil", "keys": {}}, headers=auth(alice))).status_code == 400
    assert (await client.post("/api/push/subscribe", json=SUB, headers=auth(alice))).status_code == 200
    assert (await client.post("/api/push/subscribe", json=SUB, headers=auth(alice))).status_code == 200  # idempotent
    assert (await client.post("/api/push/test", headers=auth(alice))).json() == {"sent": 1}
    assert (await client.post("/api/push/test", headers=auth(bob))).json() == {"sent": 0}  # bob has no devices
    await client.post("/api/push/unsubscribe", json=SUB, headers=auth(alice))
    assert (await client.post("/api/push/test", headers=auth(alice))).json() == {"sent": 0}


async def test_reminder_is_pushed_once_when_due(client, alice, sent):
    await client.post("/api/push/subscribe", json=SUB, headers=auth(alice))
    tok = await session_for(client, alice)
    soon = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    later = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    await client.post("/tools/save_note", json={"text": "Call Mama Tobi", "remind_at": soon}, headers=tool_headers(tok))
    await client.post("/tools/save_note", json={"text": "Pay rent", "remind_at": later}, headers=tool_headers(tok))
    await client.post("/tools/save_note", json={"text": "plain note"}, headers=tool_headers(tok))

    assert await push.run_due() == 0  # nothing due yet
    in_10 = datetime.now(timezone.utc) + timedelta(minutes=10)
    # Two workers ticking at the same moment: the transactional claim sends it exactly once.
    results = await asyncio.gather(push.run_due(in_10), push.run_due(in_10))
    assert sum(results) == 1 and len(sent) == 1
    assert "Call Mama Tobi" in sent[0][1] and "/library?tab=reminders" in sent[0][1]
    assert await push.run_due(in_10) == 0  # never twice

    notes = [d.to_dict() async for d in fs().collection("users").document(alice["uid"]).collection("notes").stream()]
    called = next(n for n in notes if n["text"] == "Call Mama Tobi")
    assert called["notifiedDevices"] == 1 and called.get("notifiedAt")


async def test_done_or_deleted_reminders_are_cancelled(client, alice, sent):
    await client.post("/api/push/subscribe", json=SUB, headers=auth(alice))
    tok = await session_for(client, alice)
    soon = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
    a = (await client.post("/tools/save_note", json={"text": "A", "remind_at": soon}, headers=tool_headers(tok))).json()["result"]
    b = (await client.post("/tools/save_note", json={"text": "B", "remind_at": soon}, headers=tool_headers(tok))).json()["result"]
    await client.patch(f"/api/library/notes/{a['note_id']}", json={"done": True}, headers=auth(alice))
    await client.delete(f"/api/library/notes/{b['note_id']}", headers=auth(alice))
    assert await push.run_due(datetime.now(timezone.utc) + timedelta(hours=1)) == 0 and sent == []
    # Un-ticking "done" puts the reminder back.
    await client.patch(f"/api/library/notes/{a['note_id']}", json={"done": False}, headers=auth(alice))
    assert await push.run_due(datetime.now(timezone.utc) + timedelta(hours=1)) == 1


async def test_gone_devices_are_forgotten(client, alice, monkeypatch):
    class Gone(Exception):
        response = type("R", (), {"status_code": 410})()

    def fake(sub, payload):
        raise Gone("expired")

    monkeypatch.setattr(push, "_webpush", fake)
    await client.post("/api/push/subscribe", json=SUB, headers=auth(alice))
    assert (await client.post("/api/push/test", headers=auth(alice))).json() == {"sent": 0}
    subs = [d async for d in fs().collection("users").document(alice["uid"]).collection("push").stream()]
    assert subs == []


def test_parse_when():
    assert push._parse_when("2026-12-18T15:00:00+01:00") == datetime(2026, 12, 18, 14, 0, tzinfo=timezone.utc)
    assert push._parse_when("2026-12-18T15:00:00") == datetime(2026, 12, 18, 14, 0, tzinfo=timezone.utc)  # Lagos assumed
    assert push._parse_when("tomorrow 3pm") is None and push._parse_when(None) is None
