"""Firestore security rules, exercised through the emulator's REST API as real signed-in users."""

import httpx

from tests.conftest import FS, PROJECT, session_for, tool_headers

DOCS = f"{FS}/v1/projects/{PROJECT}/databases/(default)/documents"


def as_user(u):
    return {"authorization": f"Bearer {u['id_token']}"}


async def seed_order(client, user):
    tok = await session_for(client, user)
    await client.post("/tools/create_order", json={"items": [{"name": "suya", "quantity": 1}]}, headers=tool_headers(tok))


async def test_owner_can_read_own_business_data(client, alice):
    await seed_order(client, alice)
    async with httpx.AsyncClient() as c:
        r = await c.get(f"{DOCS}/users/{alice['uid']}/orders", headers=as_user(alice))
    assert r.status_code == 200 and len(r.json()["documents"]) == 1


async def test_cannot_read_someone_elses_data(client, alice, bob):
    await seed_order(client, alice)
    async with httpx.AsyncClient() as c:
        r = await c.get(f"{DOCS}/users/{alice['uid']}/orders", headers=as_user(bob))
    assert r.status_code == 403


async def test_unauthenticated_cannot_read(client, alice):
    await seed_order(client, alice)
    async with httpx.AsyncClient() as c:
        r = await c.get(f"{DOCS}/users/{alice['uid']}/orders")
    assert r.status_code == 403


async def test_client_cannot_write_business_data(alice):
    async with httpx.AsyncClient() as c:
        r = await c.post(f"{DOCS}/users/{alice['uid']}/orders", headers=as_user(alice),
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
