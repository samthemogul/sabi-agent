"""Phase 7: request ids, metrics, JSON logs."""

import json
import logging

import observability
from tests.conftest import session_for, tool_headers


async def test_request_id_echoed_and_metrics(client, alice):
    r = await client.get("/health", headers={"x-request-id": "abc-123"})
    assert r.headers["x-request-id"] == "abc-123"
    assert len((await client.get("/health")).headers["x-request-id"]) == 16  # generated
    bad = await client.get("/health", headers={"x-request-id": "<script>"})
    assert bad.headers["x-request-id"] != "<script>"  # never reflect junk

    tok = await session_for(client, alice)
    await client.post("/tools/list_notes", json={}, headers=tool_headers(tok))
    await client.post("/tools/send_email", json={"to": "x@example.com", "subject": "s", "body": "b"}, headers=tool_headers(tok))
    text = (await client.get("/metrics")).text  # open in emulator mode; token/404 in production
    assert 'sabi_http_requests_total{route="/tools/{tool_name}",method="POST",status="200"}' in text
    assert 'sabi_tool_calls_total{tool="list_notes",source="webhook",ok="true"}' in text
    assert 'sabi_tool_calls_total{tool="send_email",source="webhook",ok="false"}' in text  # email unconfigured in tests
    assert 'le="+Inf"' in text


def test_json_log_line_has_request_id():
    token = observability.request_id.set("rid-42")
    try:
        rec = logging.LogRecord("sabi.http", logging.INFO, __file__, 1, "GET %s", ("/x",), None)
        observability._ContextFilter().filter(rec)
        rec.http = {"route": "/x", "status": 200}
        out = json.loads(observability.JsonFormatter().format(rec))
    finally:
        observability.request_id.reset(token)
    assert out["rid"] == "rid-42" and out["msg"] == "GET /x" and out["http"]["status"] == 200


def test_uid_hash_is_stable_and_not_the_uid():
    h = observability.uid_hash("user-123")
    assert h == observability.uid_hash("user-123") and "user-123" not in h and len(h) == 12
