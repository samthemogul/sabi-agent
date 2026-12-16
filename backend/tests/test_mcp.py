from tests.conftest import session_for

H = {"content-type": "application/json", "accept": "application/json, text/event-stream", "mcp-protocol-version": "2025-06-18"}


def rpc(method, params=None, id_=1):
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}}


async def test_mcp_requires_auth(client):
    r = await client.post("/mcp", json=rpc("tools/list"), headers=H)
    assert r.status_code == 401


async def test_mcp_tools_list_and_call(client, alice):
    tok = await session_for(client, alice, "chatM")
    auth = {**H, "authorization": f"Bearer {tok}", "x-sabi-secret": "test-tool-secret"}
    names = [t["name"] for t in (await client.post("/mcp", json=rpc("tools/list"), headers=auth)).json()["result"]["tools"]]
    assert {"save_note", "send_email", "track_application"} <= set(names)
    assert "create_order" not in names

    r = await client.post("/mcp", headers=auth, json=rpc("tools/call", {
        "name": "save_note", "arguments": {"text": "Restock pepper", "remind_at": "2026-12-18T09:00:00+01:00"}}, 2))
    result = r.json()["result"]
    assert result["isError"] is False and result["structuredContent"]["text"] == "Restock pepper"

    from store import UserStore

    notes, _ = await UserStore(alice["uid"]).list("notes")
    assert notes[0]["text"] == "Restock pepper" and notes[0]["chatId"] == "chatM"
    activity, _ = await UserStore(alice["uid"]).list("activity")
    assert activity[0]["source"] == "mcp"
