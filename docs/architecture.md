# Sabi — Architecture

```
 ┌──────────────┐  speech (WebRTC)   ┌───────────────────────────┐
 │  User (mic)  │ ─────────────────▶ │  ElevenLabs Agent         │
 │  browser /   │ ◀───────────────── │  ASR → LLM → TTS          │
 │  phone       │   Pidgin reply     │  system prompt: "Sabi"    │
 └──────────────┘                    └────────────┬──────────────┘
                                                  │ tool call (JSON args)
                              ┌───────────────────┴───────────────────┐
                              │ MCP (streamable HTTP)   or   webhook  │
                              ▼  POST /mcp                POST /tools/{name}
                    ┌──────────────────────────────────────────────────┐
                    │ FastAPI (backend/main.py)                        │
                    │  ├─ mcp_server.py  MCPServer, 8 tools            │
                    │  ├─ /tools/{name}  ElevenLabs server tools       │
                    │  └─ /api/*         dashboard REST                │
                    │            │ all three call ▼                    │
                    │  tools.run_tool(name, args, source)              │
                    │    validate (pydantic) → execute → activity_log  │
                    └───────────┬────────────────────────┬─────────────┘
                                ▼                        ▼
                         SQLite (db.py)            Resend / SMTP
                                ▲
                                │ GET /api/state every 2s
                    ┌───────────┴──────────────────────────────────────┐
                    │ React + TS dashboard (Vercel)                    │
                    │  Orders · Notes · Applications · Activity log    │
                    │  "Talk to Sabi" → @elevenlabs/react (WebRTC)     │
                    └──────────────────────────────────────────────────┘
```

## Design decisions

**One tool registry, three transports.** `tools.TOOLS` maps each tool name to a pydantic input
model and a plain function. MCP, ElevenLabs webhooks and the REST API all go through
`run_tool`, so validation, error messages and activity logging are identical regardless of how
the agent is wired. Switching the agent between MCP and webhooks needs no backend change.

**Failures are data, not exceptions.** The webhook endpoint always returns HTTP 200 with
`{"ok": false, "error": "..."}` on a tool failure. The agent can then read the reason and say it
out loud ("Email no gree send — the server never set up email"), instead of getting an opaque
HTTP error. Every failure is also written to `activity_log` with `success = 0`, and the dashboard
shows it in red. Over MCP, failures come back as `isError: true` tool results.

**Confirmation lives in the prompt, not the server.** The agent repeats details back and asks
"Na correct?" before `create_order` or `send_email`. The server validates shape (for example,
a malformed email address is rejected) but doesn't run a second confirmation round-trip,
because voice latency matters more than belt-and-braces here.

**Times: kept as said vs. normalised.** `delivery_time` is stored exactly as spoken ("7pm"), since
that's what a kitchen needs. `remind_at` is ISO 8601 so reminders can be scheduled later. The
agent gets `{{system__time_utc}}` in its prompt to resolve "Wednesday 3pm" to a date.

**Polling over WebSockets.** `/api/state` returns all four panels in one request (~1 ms
server time on SQLite). Polling every 2 s meets the "~2 s after the voice action" bar, survives
serverless/edge proxies, and pauses when the tab is hidden.

**Stateless MCP.** The MCP app runs with `stateless_http=True, json_response=True`, so any
instance can answer any request and there's no session affinity to worry about on Render.

## Security

- `TOOL_SECRET` gates `/tools/*` (`X-Sabi-Secret` header) and `/mcp` (same header or
  `Authorization: Bearer`). It's set as a request header on the ElevenLabs tool definitions.
- Dashboard `/api/*` routes are open. That's fine for a public demo of sample data, but a
  real deployment would add per-business auth (see "next" in the README).
- No secrets live in the repo. `.env.example` files only.

## Latency

`activity_log.duration_ms` records server-side tool execution time (validate + DB write).
Locally it's 1–2 ms for DB tools; `send_email` is dominated by the Resend API call (~200–400 ms).
End-to-end voice latency (end of speech → agent reply) is dominated by ElevenLabs
ASR + LLM + TTS and by the network hop to the backend. Measure it from the
conversation's timings in the ElevenLabs dashboard (Call history → a conversation).
