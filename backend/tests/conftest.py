"""Test harness: runs against the Firebase emulators (Firestore :8080, Auth :9099).

Start them first:  firebase emulators:start --only auth,firestore --project demo-sabi
or run everything: firebase emulators:exec --only auth,firestore --project demo-sabi "cd backend && .venv/bin/pytest"
"""

import os

# Must be set before the app modules import Firebase/Firestore.
os.environ.setdefault("FIRESTORE_EMULATOR_HOST", "127.0.0.1:8080")
os.environ.setdefault("FIREBASE_AUTH_EMULATOR_HOST", "127.0.0.1:9099")
os.environ["FIREBASE_PROJECT_ID"] = "demo-sabi"
os.environ["TOOL_SECRET"] = "test-tool-secret"
os.environ["SESSION_SIGNING_KEY"] = "test-signing-key-0123456789-abcdefghijklmnop"
os.environ["RESEND_API_KEY"] = ""  # never send real mail from tests
os.environ["SMTP_HOST"] = ""
os.environ["GOOGLE_CLIENT_ID"] = "test-client-id.apps.googleusercontent.com"
os.environ["GOOGLE_CLIENT_SECRET"] = "test-client-secret"
os.environ["TOKEN_ENCRYPTION_KEY"] = "KagZMM068IT6WGKBfVULT3q8JTXiWzWg8AtZvkl-pc8="
os.environ["PUBLIC_API_URL"] = "http://test"
os.environ["FRONTEND_URL"] = "http://app.test"
os.environ["SMS_PROVIDER"] = "termii"
os.environ["TERMII_API_KEY"] = "test-termii-key"
os.environ["TERMII_SENDER_ID"] = "Sabi"
os.environ["SMS_DAILY_LIMIT"] = "3"
os.environ["ANTHROPIC_API_KEY"] = "test-anthropic-key"  # call_model is faked in tests; never hits the API
os.environ["RESEARCH_DAILY_LIMIT"] = "2"
os.environ["VAPID_PUBLIC_KEY"] = "BTest-public-key"  # sending is faked in tests (push._webpush)
os.environ["VAPID_PRIVATE_KEY"] = "test-private-key"
os.environ["PUSH_SCHEDULER"] = "off"  # tests call push.run_due() directly

import httpx  # noqa: E402
import pytest  # noqa: E402

PROJECT = "demo-sabi"
FS = f"http://{os.environ['FIRESTORE_EMULATOR_HOST']}"
AUTH = f"http://{os.environ['FIREBASE_AUTH_EMULATOR_HOST']}"


@pytest.fixture(scope="session")
async def app():
    """Run the app lifespan (MCP session manager) in its own task.

    anyio cancel scopes must be exited by the task that entered them, and pytest may tear down a
    session fixture from a different task, so the lifespan lives in a dedicated task we signal.
    """
    import asyncio

    from main import app as fastapi_app

    started, stop = asyncio.Event(), asyncio.Event()

    async def run_lifespan():
        async with fastapi_app.router.lifespan_context(fastapi_app):
            started.set()
            await stop.wait()

    task = asyncio.create_task(run_lifespan())
    await started.wait()
    yield fastapi_app
    stop.set()
    await task


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture(autouse=True)
async def clean_emulators():
    import ratelimit

    ratelimit.reset_all()
    async with httpx.AsyncClient() as c:
        await c.delete(f"{FS}/emulator/v1/projects/{PROJECT}/databases/(default)/documents")
        await c.delete(f"{AUTH}/emulator/v1/projects/{PROJECT}/accounts")
    yield


async def sign_up(email: str) -> dict:
    """Create a user in the Auth emulator and return {uid, id_token}."""
    async with httpx.AsyncClient() as c:
        r = await c.post(
            f"{AUTH}/identitytoolkit.googleapis.com/v1/accounts:signUp?key=fake-api-key",
            json={"email": email, "password": "password123", "returnSecureToken": True},
        )
        r.raise_for_status()
        data = r.json()
    return {"uid": data["localId"], "id_token": data["idToken"], "email": email}


@pytest.fixture
async def alice():
    return await sign_up("alice@example.com")


@pytest.fixture
async def bob():
    return await sign_up("bob@example.com")


async def session_for(client, user, chat_id="chat1") -> str:
    r = await client.post("/api/sessions", json={"chat_id": chat_id},
                          headers={"authorization": f"Bearer {user['id_token']}"})
    assert r.status_code == 200, r.text
    return r.json()["session_token"]


def tool_headers(session_token: str | None, secret: str | None = "test-tool-secret") -> dict:
    h = {}
    if secret is not None:
        h["x-sabi-secret"] = secret
    if session_token is not None:
        h["x-sabi-session"] = session_token
    return h
