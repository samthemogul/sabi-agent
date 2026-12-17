"""Firestore security rules, exercised through the emulator's REST API as real signed-in users."""

import httpx

from tests.conftest import FS, PROJECT, session_for, tool_headers

DOCS = f"{FS}/v1/projects/{PROJECT}/databases/(default)/documents"


def as_user(u):
    return {"authorization": f"Bearer {u['id_token']}"}


async def seed_note(client, user):
    tok = await session_for(client, user)
    await client.post("/tools/save_note", json={"text": "Restock pepper"}, headers=tool_headers(tok))


async def test_owner_can_read_own_business_data(client, alice):
    await seed_note(client, alice)
    async with httpx.AsyncClient() as c:
        r = await c.get(f"{DOCS}/users/{alice['uid']}/notes", headers=as_user(alice))
    assert r.status_code == 200 and len(r.json()["documents"]) == 1


async def test_cannot_read_someone_elses_data(client, alice, bob):
    await seed_note(client, alice)
    async with httpx.AsyncClient() as c:
        r = await c.get(f"{DOCS}/users/{alice['uid']}/notes", headers=as_user(bob))
    assert r.status_code == 403


async def test_unauthenticated_cannot_read(client, alice):
    await seed_note(client, alice)
    async with httpx.AsyncClient() as c:
        r = await c.get(f"{DOCS}/users/{alice['uid']}/notes")
    assert r.status_code == 403


async def test_client_cannot_write_business_data(alice):
    async with httpx.AsyncClient() as c:
        r = await c.post(f"{DOCS}/users/{alice['uid']}/notes", headers=as_user(alice),
                         json={"fields": {"status": {"stringValue": "delivered"}}})
    assert r.status_code == 403


async def test_client_can_create_own_chat_with_valid_shape(alice, bob):
    chat = {"fields": {"title": {"stringValue": "Jollof orders"}, "pinned": {"booleanValue": False}}}
    async with httpx.AsyncClient() as c:
        ok = await c.post(f"{DOCS}/users/{alice['uid']}/chats?documentId=c1", headers=as_user(alice), json=chat)
        other = await c.post(f"{DOCS}/users/{alice['uid']}/chats?documentId=c2", headers=as_user(bob), json=chat)
        bad = await c.post(f"{DOCS}/users/{alice['uid']}/chats?documentId=c3", headers=as_user(alice),
                           json={"fields": {"title": {"stringValue": "x"}, "isAdmin": {"booleanValue": True}}})
    assert ok.status_code == 200
    assert other.status_code == 403
    assert bad.status_code == 403


async def test_integrations_never_readable(alice):
    async with httpx.AsyncClient() as c:
        r = await c.get(f"{DOCS}/users/{alice['uid']}/integrations/google", headers=as_user(alice))
    assert r.status_code == 403


async def test_phase4_to_6_collections(client, alice, bob, monkeypatch):
    """Research jobs: owner-read only. Push subscriptions and the reminder queue: never client-readable."""
    import research
    from store import UserStore

    async def fake(**_):
        from types import SimpleNamespace as NS
        return NS(stop_reason="end_turn", content=[NS(type="text", text="ok", model_dump=lambda: {})], usage=None)

    monkeypatch.setattr(research, "call_model", fake)
    job = await research.start_research(UserStore(alice["uid"]), research.ResearchInput(task="find x"), {})
    sub = {"endpoint": "https://push.example/abc", "keys": {"p256dh": "k", "auth": "a"}}
    await client.post("/api/push/subscribe", json=sub, headers=as_user(alice))
    tok = await session_for(client, alice)
    await client.post("/tools/save_note", json={"text": "r", "remind_at": "2030-01-01T09:00:00+01:00"}, headers=tool_headers(tok))

    async with httpx.AsyncClient() as c:
        research_doc = f"{DOCS}/users/{alice['uid']}/research/{job['job_id']}"
        assert (await c.get(research_doc, headers=as_user(alice))).status_code == 200
        assert (await c.get(research_doc, headers=as_user(bob))).status_code == 403
        assert (await c.patch(research_doc, json={"fields": {"status": {"stringValue": "done"}}}, headers=as_user(alice))).status_code == 403
        assert (await c.get(f"{DOCS}/users/{alice['uid']}/push", headers=as_user(alice))).status_code == 403
        assert (await c.get(f"{DOCS}/reminders_due", headers=as_user(alice))).status_code == 403
        # Messages: the camera attachment flag is value-checked.
        chat = f"{DOCS}/users/{alice['uid']}/chats/c9/messages"
        bad = {"fields": {"kind": {"stringValue": "text"}, "role": {"stringValue": "user"}, "text": {"stringValue": "hi"},
                          "attachment": {"stringValue": "https://evil"}, "createdAt": {"timestampValue": "2026-12-17T10:00:00Z"}}}
        assert (await c.post(chat, json=bad, headers=as_user(alice))).status_code == 403
        bad["fields"]["attachment"] = {"stringValue": "camera"}
        assert (await c.post(chat, json=bad, headers=as_user(alice))).status_code == 200
