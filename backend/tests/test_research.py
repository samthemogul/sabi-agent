"""Phase 4: research agent (background job), cancel, daily cap, and Claude chat titles.

The Claude call (research.call_model) is replaced by scripted fakes; Firestore/Auth are the emulators.
"""

import asyncio
from types import SimpleNamespace as NS

import pytest

import research
from store import UserStore, client as fs_client, utcnow
from tests.conftest import session_for, tool_headers


def auth(u):
    return {"authorization": f"Bearer {u['id_token']}"}


@pytest.fixture(autouse=True)
def no_real_page_fetches(monkeypatch):
    """Product-image lookups would hit real store sites; tests decide what each page 'has'."""
    pages = {"https://www.konga.com/fan-2": "https://www-konga-com-res.cloudinary.com/fan2.jpg"}

    async def fake(url, hops=2):
        return pages.get(url)

    monkeypatch.setattr(research, "fetch_page_image", fake)


def block(type_, **kw):
    b = NS(type=type_, **kw)
    b.model_dump = lambda: {"type": type_, **kw}
    return b


def reply(stop, *content):
    return NS(stop_reason=stop, content=list(content), usage=NS(input_tokens=100, output_tokens=50))


def script(*responses):
    """A fake call_model that returns the given responses in order and records each request."""
    calls = []

    async def fake(**kwargs):
        calls.append(kwargs)
        r = responses[min(len(calls) - 1, len(responses) - 1)]
        if isinstance(r, Exception):
            raise r
        if callable(r):
            return await r()
        return r

    fake.calls = calls
    return fake


async def wait_job(uid, job_id, until=("done", "failed", "cancelled"), timeout=10):
    ref = UserStore(uid).col("research").document(job_id)
    for _ in range(int(timeout / 0.05)):
        d = (await ref.get()).to_dict()
        if d and d["status"] in until:
            return d
        await asyncio.sleep(0.05)
    raise AssertionError(f"job stuck: {d}")


SHOPPING = [
    reply("tool_use",
          block("text", text="Let me plan."),
          block("server_tool_use", id="s1", name="web_search", input={"query": "rechargeable fan under 40000 naira jumia"}),
          block("web_search_tool_result", tool_use_id="s1", content=[
              {"type": "web_search_result", "url": "https://www.jumia.com.ng/fan-1.html", "title": "Rechargeable Fan 16\""},
              {"type": "web_search_result", "url": "https://www.konga.com/fan-2", "title": "Konga fan"}]),
          block("tool_use", id="t1", name="set_plan", input={"steps": ["Search Jumia and Konga", "Compare prices"]}),
          block("tool_use", id="t2", name="update_step", input={"index": 0, "status": "doing"})),
    reply("tool_use",
          block("server_tool_use", id="s2", name="web_fetch", input={"url": "https://www.jumia.com.ng/fan-1.html"}),
          block("web_fetch_tool_result", tool_use_id="s2", content={"type": "web_fetch_result", "url": "https://www.jumia.com.ng/fan-1.html"}),
          block("tool_use", id="t3", name="update_step", input={"index": 0, "status": "done", "finding": "Jumia has 16-inch fans from ₦32k."}),
          block("tool_use", id="t4", name="show_products", input={"products": [
              {"title": "Lontor 16\" Rechargeable Fan", "price_ngn": 32500, "store": "Jumia", "url": "https://www.jumia.com.ng/fan-1.html",
               "image_url": "https://ng.jumia.is/fan.jpg", "rating": 4.3, "note": "Cheapest with solar input"},
              {"title": "Evil", "store": "X", "url": "javascript:alert(1)"},
              {"title": "Konga fan", "price_text": "₦38,000", "store": "Konga", "url": "https://www.konga.com/fan-2", "image_url": "data:x"}]}),
          block("tool_use", id="t5", name="offer_choices", input={"question": "Which size?", "options": ["16 inch", "18 inch"]}),
          block("tool_use", id="t6", name="update_step", input={"index": 7, "status": "done"})),
    reply("end_turn", block("text", text="**Best pick:** the Lontor fan at ₦32,500 on [Jumia](https://www.jumia.com.ng/fan-1.html).")),
]


async def test_research_job_end_to_end(client, alice, monkeypatch):
    fake = script(*SHOPPING)
    monkeypatch.setattr(research, "call_model", fake)
    tok = await session_for(client, alice, chat_id="chatR")
    r = (await client.post("/tools/research", json={"task": "I wan buy rechargeable fan under 40k"}, headers=tool_headers(tok))).json()
    assert r["ok"] is True and r["result"]["status"] == "running"
    job = await wait_job(alice["uid"], r["result"]["job_id"])

    assert job["status"] == "done" and job["chatId"] == "chatR"
    assert job["summary"].startswith("**Best pick:**")
    assert [p["text"] for p in job["plan"]] == ["Search Jumia and Konga", "Compare prices"]
    assert job["plan"][0]["status"] == "done" and "₦32k" in job["plan"][0]["finding"]
    # Unsafe URLs are dropped; a non-http image is removed but the product kept.
    assert [p["store"] for p in job["products"]] == ["Jumia", "Konga"]
    assert job["products"][0]["priceNgn"] == 32500 and job["products"][0]["rating"] == 4.3
    # A data: image is rejected, then filled from the product page's og:image.
    assert job["products"][1]["imageUrl"] == "https://www-konga-com-res.cloudinary.com/fan2.jpg" and job["products"][1]["priceText"] == "₦38,000"
    assert job["choices"] == {"question": "Which size?", "options": ["16 inch", "18 inch"]}
    assert {s["site"] for s in job["sources"]} == {"jumia.com.ng", "konga.com"}
    kinds = [e["kind"] for e in job["log"]]
    assert "search" in kinds and "read" in kinds and kinds[-1] == "done"
    assert job["usage"]["searches"] == 1 and job["usage"]["fetches"] == 1 and job["usage"]["input"] == 300

    # Request shape: server tools + display tools, adaptive thinking, the task with today's date.
    first = fake.calls[0]
    names = [t["name"] for t in first["tools"]]
    assert names[:2] == ["web_search", "web_fetch"] and "show_products" in names
    assert first["tools"][0]["type"] == "web_search_20260209" and first["thinking"] == {"type": "adaptive"}
    assert "user_location" not in first["tools"][0]  # the search tool rejects country NG (live 400)
    # Prompt caching: fixed breakpoint on the instructions + automatic caching of the conversation.
    assert first["cache_control"] == {"type": "ephemeral"} and first["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert job["usage"]["costUsd"] > 0
    assert "rechargeable fan under 40k" in first["messages"][0]["content"]
    # Bad step index came back to the model as an error tool_result, not a crash.
    # (all calls share one growing list: user, asst, results, asst, results, asst)
    results = fake.calls[-1]["messages"][4]["content"]
    assert any(x.get("is_error") for x in results)


async def test_pause_turn_is_resumed(client, alice, monkeypatch):
    fake = script(reply("pause_turn", block("server_tool_use", id="s1", name="web_search", input={"query": "q"})),
                  reply("end_turn", block("text", text="Done.")))
    monkeypatch.setattr(research, "call_model", fake)
    r = await research.start_research(UserStore(alice["uid"]), research.ResearchInput(task="check something"), {})
    job = await wait_job(alice["uid"], r["job_id"])
    assert job["status"] == "done" and job["summary"] == "Done." and len(fake.calls) == 2
    # The paused assistant turn is sent back as-is, with no extra user message.
    msgs = fake.calls[-1]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "assistant"]


async def test_research_failure_is_shown(client, alice, monkeypatch):
    class RateLimitError(Exception):
        pass

    monkeypatch.setattr(research, "call_model", script(RateLimitError("429")))
    r = await research.start_research(UserStore(alice["uid"]), research.ResearchInput(task="anything"), {})
    job = await wait_job(alice["uid"], r["job_id"])
    assert job["status"] == "failed" and "busy" in job["error"]


async def test_cancel(client, alice, bob, monkeypatch):
    async def slow():
        await asyncio.sleep(0.3)
        return reply("tool_use", block("tool_use", id="t", name="set_plan", input={"steps": ["a"]}))

    monkeypatch.setattr(research, "call_model", script(slow))
    r = await research.start_research(UserStore(alice["uid"]), research.ResearchInput(task="long one"), {})
    jid = r["job_id"]
    assert (await client.post(f"/api/research/{jid}/cancel", headers=auth(bob))).status_code == 404  # not bob's
    c = await client.post(f"/api/research/{jid}/cancel", headers=auth(alice))
    assert c.status_code == 200 and c.json()["status"] == "cancelling"
    job = await wait_job(alice["uid"], jid)
    assert job["status"] == "cancelled"


async def test_daily_cap_and_not_configured(client, alice, monkeypatch):
    monkeypatch.setattr(research, "call_model", script(reply("end_turn", block("text", text="ok"))))
    # Separate chats: one chat runs one research job at a time.
    for i in range(2):  # RESEARCH_DAILY_LIMIT=2 in tests
        tok = await session_for(client, alice, chat_id=f"cap{i}")
        assert (await client.post("/tools/research", json={"task": f"find x{i}"}, headers=tool_headers(tok))).json()["ok"]
    tok = await session_for(client, alice, chat_id="cap-extra")
    r = (await client.post("/tools/research", json={"task": "find y"}, headers=tool_headers(tok))).json()
    assert r["ok"] is False and "limit of 2" in r["error"]
    await asyncio.sleep(0.2)

    monkeypatch.setattr(research, "available", lambda: False)
    r = (await client.post("/tools/research", json={"task": "find z"}, headers=tool_headers(tok))).json()
    assert r["ok"] is False and "ANTHROPIC_API_KEY" in r["error"]
    c = (await client.get("/api/connectors", headers=auth(alice))).json()
    assert c["research"]["available"] is False


async def _chat(uid, chat_id, title_source="auto", messages=()):
    ref = fs_client().collection("users").document(uid).collection("chats").document(chat_id)
    await ref.set({"title": "I wan start small poultry…", "titleSource": title_source, "createdAt": utcnow()})
    for i, (role, text) in enumerate(messages):
        await ref.collection("messages").add({"kind": "text", "role": role, "text": text, "createdAt": utcnow()})
    return ref


async def test_chat_title(client, alice, bob, monkeypatch):
    fake = script(reply("end_turn", block("text", text='"Poultry business in Ibadan."')))
    monkeypatch.setattr(research, "call_model", fake)
    ref = await _chat(alice["uid"], "c1", messages=[("user", "I wan start small poultry for Ibadan"), ("agent", "Sharp move…")])

    assert (await client.post("/api/chats/c1/title", headers=auth(bob))).status_code == 404
    r = (await client.post("/api/chats/c1/title", headers=auth(alice))).json()
    assert r == {"title": "Poultry business in Ibadan", "titleSource": "agent"}
    assert (await ref.get()).to_dict()["title"] == "Poultry business in Ibadan"
    assert "User: I wan start small poultry" in fake.calls[0]["messages"][0]["content"]
    assert fake.calls[0]["output_config"] == {"effort": "low"}

    # Once titled, never again (one call per chat).
    assert (await client.post("/api/chats/c1/title", headers=auth(alice))).json()["skipped"] is True
    assert len(fake.calls) == 1

    # A user rename is never overridden.
    await _chat(alice["uid"], "c2", title_source="user", messages=[("user", "hello")])
    assert (await client.post("/api/chats/c2/title", headers=auth(alice))).json()["titleSource"] == "user"
    assert len(fake.calls) == 1
    assert (await client.post("/api/chats/bad.id/title", headers=auth(alice))).status_code == 400


def test_jumia_image_from_product_number():
    url = "https://www.jumia.com.ng/sonik-16-inches-rechargeable-wall-fan-419213511.html"
    assert research.jumia_image(url).endswith("/product/11/5312914/1.jpg")
    assert research.jumia_image("https://www.jumia.com.ng/x-mpg10224736.html") is None
    assert research.jumia_image("https://jumia.com.ng.evil.com/x-419213511.html") is None


def test_image_from_html_and_cost():
    html = '<head><meta property="og:image" content="https://ng.jumia.is/p/1.jpg?v=2&amp;x=1"></head>'
    assert research._image_from_html(html, "https://www.jumia.com.ng/x") == "https://ng.jumia.is/p/1.jpg?v=2&x=1"
    assert research._image_from_html('<meta property="og:image" content="/img/a.jpg">', "https://slot.ng/p") == "https://slot.ng/img/a.jpg"
    assert research._image_from_html("<head></head>", "https://x.ng") is None
    # The real 17 Dec job: 394,186 in / 7,177 out / 6 searches on Opus 5.5 = $1.78 uncached.
    assert research.estimate_cost("claude-opus-5-5", {"input": 394186, "output": 7177, "searches": 6}) == 1.7803
    assert research.estimate_cost("claude-opus-5-5", {"cacheRead": 1_000_000}) == 0.2


async def test_page_fetch_ssrf_guard():
    assert not await research._public_https("https://127.0.0.1/x")
    assert not await research._public_https("https://localhost/admin")
    assert not await research._public_https("http://example.com/")  # https only
    assert not await research._public_https("https://example.com:8443/")  # no odd ports
