"""Phase 2: chats and messages — client writes under rules, server-side recursive delete."""

import httpx

from tests.conftest import FS, PROJECT

DOCS = f"{FS}/v1/projects/{PROJECT}/databases/(default)/documents"
NOW = {"timestampValue": "2026-12-16T12:00:00Z"}


def as_user(u):
    return {"authorization": f"Bearer {u['id_token']}"}


def chat_doc(title="Jollof orders", **extra):
    fields = {"title": {"stringValue": title}, "pinned": {"booleanValue": False}, "createdAt": NOW, "updatedAt": NOW}
    fields.update(extra)
    return {"fields": fields}


def msg_doc(text="hello", **extra):
    fields = {"kind": {"stringValue": "text"}, "role": {"stringValue": "user"}, "text": {"stringValue": text},
              "via": {"stringValue": "text"}, "createdAt": NOW}
    fields.update(extra)
    return {"fields": fields}


async def make_chat(c, user, chat_id="c1", n_messages=3):
    base = f"{DOCS}/users/{user['uid']}/chats"
    r = await c.post(f"{base}?documentId={chat_id}", headers=as_user(user), json=chat_doc())
    assert r.status_code == 200, r.text
    for i in range(n_messages):
        r = await c.post(f"{base}/{chat_id}/messages", headers=as_user(user), json=msg_doc(f"m{i}"))
        assert r.status_code == 200, r.text
    return base


async def test_owner_writes_chat_and_messages(alice):
    async with httpx.AsyncClient() as c:
        base = await make_chat(c, alice)
        r = await c.get(f"{base}/c1/messages", headers=as_user(alice))
    assert len(r.json()["documents"]) == 3


async def test_messages_are_append_only(alice):
    async with httpx.AsyncClient() as c:
        base = await make_chat(c, alice, n_messages=1)
        msgs = (await c.get(f"{base}/c1/messages", headers=as_user(alice))).json()["documents"]
        name = msgs[0]["name"].split("/documents/")[1]
        upd = await c.patch(f"{DOCS}/{name}", headers=as_user(alice), json=msg_doc("edited"))
        dele = await c.delete(f"{DOCS}/{name}", headers=as_user(alice))
    assert upd.status_code == 403 and dele.status_code == 403


async def test_message_shape_is_enforced(alice):
    async with httpx.AsyncClient() as c:
        base = await make_chat(c, alice, n_messages=0)
        bad_kind = await c.post(f"{base}/c1/messages", headers=as_user(alice), json=msg_doc(kind={"stringValue": "admin"}))
        extra_key = await c.post(f"{base}/c1/messages", headers=as_user(alice), json=msg_doc(isSystem={"booleanValue": True}))
        no_ts = {"fields": {"kind": {"stringValue": "text"}, "text": {"stringValue": "x"}}}
        missing_ts = await c.post(f"{base}/c1/messages", headers=as_user(alice), json=no_ts)
    assert bad_kind.status_code == extra_key.status_code == missing_ts.status_code == 403


async def test_cannot_write_into_someone_elses_chat(alice, bob):
    async with httpx.AsyncClient() as c:
        base = await make_chat(c, alice, n_messages=0)
        r = await c.post(f"{base}/c1/messages", headers=as_user(bob), json=msg_doc("sneaky"))
    assert r.status_code == 403


async def test_chat_field_validation(alice):
    base = f"{DOCS}/users/{alice['uid']}/chats"
    async with httpx.AsyncClient() as c:
        long_title = await c.post(f"{base}?documentId=x1", headers=as_user(alice), json=chat_doc("x" * 121))
        bad_folder = await c.post(f"{base}?documentId=x2", headers=as_user(alice), json=chat_doc(folder={"integerValue": "3"}))
        ok_folder = await c.post(f"{base}?documentId=x3", headers=as_user(alice), json=chat_doc(folder={"stringValue": "Shop"}))
        client_delete = await c.delete(f"{base}/x3", headers=as_user(alice))
    assert long_title.status_code == 403 and bad_folder.status_code == 403
    assert ok_folder.status_code == 200 and client_delete.status_code == 403


async def test_delete_chat_removes_messages(client, alice, bob):
    async with httpx.AsyncClient() as c:
        base = await make_chat(c, alice, "big", n_messages=5)
    # bob can't delete alice's chat (it's not in his namespace: deleting there is a no-op on his data)
    r = await client.delete("/api/chats/big", headers=as_user(bob))
    assert r.status_code == 200 and r.json()["deleted_messages"] == 0
    r = await client.delete("/api/chats/big", headers=as_user(alice))
    assert r.status_code == 200 and r.json()["deleted_messages"] == 5
    async with httpx.AsyncClient() as c:
        gone = await c.get(f"{base}/big", headers=as_user(alice))
        msgs = await c.get(f"{base}/big/messages", headers=as_user(alice))
    assert gone.status_code == 404 and msgs.json().get("documents") is None


async def test_delete_chat_requires_auth_and_valid_id(client, alice):
    assert (await client.delete("/api/chats/c1")).status_code == 401
    assert (await client.delete("/api/chats/bad.id", headers=as_user(alice))).status_code == 400
