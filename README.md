# Sabi: talk am, Sabi go do am

**Sabi** is a chat assistant for everyday Nigerians: traders, students, job seekers. You can type to
it or talk to it, in Nigerian Pidgin, English, Yorùbá, Hausa or Igbo. It saves notes and reminders,
tracks job applications, and sends email. Product research with store links is coming next. Every
action shows up as a card in the chat and lands in your **Library**: Docs & notes, Reminders,
Applications, and an Activity log of every tool call.

- **Live demo:** _TODO: Vercel URL_
- **API:** _TODO: Render URL_ (`/health`, `/tools`, `/mcp`)
- **60-second video:** _TODO: link_

> "Remind me say I get supervisor meeting Wednesday 3pm."
> → *"Wednesday, 16 December, 3pm. I go remind you."* → the reminder appears in the Library.

## Text + voice, one agent

The web app talks to a single ElevenLabs agent in two ways. Typing opens a **text-only** session;
tapping the mic opens a **voice** session (WebRTC). When you switch, the transcript so far is passed
in as the `chat_history` dynamic variable, so Sabi keeps context. Tool results stream back to the
browser (`agent_tool_response_full_payload`) and render as cards. If that event is disabled, the
app falls back to the backend's activity log.

## Languages

| Language | Understands & writes | Speaks (ElevenLabs TTS) |
|---|---|---|
| Nigerian Pidgin | ✓ | ✓ (via English voices) |
| English | ✓ | ✓ |
| Yorùbá | ✓ | ✓ Eleven v3 / v4 |
| Hausa | ✓ | ✓ Eleven v3 / v4 |
| Igbo | ✓ | ✗ not in ElevenLabs' TTS list yet, so best in text chat |

The language picker sets `preferred_language` per session and sends a contextual update mid-session;
"Auto" follows whatever the user speaks. Speech recognition quality for Yorùbá/Hausa/Igbo should be
tested per voice and model; tone-marked text works best through the text chat.

## Why Pidgin (and Yorùbá, Hausa, Igbo)

Nigerian Pidgin has 75M+ speakers and is one of the most widely spoken languages in West Africa.
Voice AI barely serves it. Yet Nigerian small businesses already run on voice: WhatsApp voice notes,
phone calls, "call me when you reach". A voice agent that understands *"abeg, remind me say I get meeting
by 7"* fits how these businesses already work. They don't need to learn a form.

## Architecture

```
Voice → ElevenLabs Agent (ASR · LLM · TTS) → MCP / webhook tools → FastAPI → SQLite → React dashboard
                                                                      └→ Resend (email)
```

There's one tool registry (`backend/tools.py`) and three ways in:

| Transport | Endpoint | Used by |
|---|---|---|
| MCP (streamable HTTP, stateless) | `POST /mcp` | ElevenLabs MCP integration, Claude Desktop, any MCP client |
| ElevenLabs server tools (webhooks) | `POST /tools/{name}` | ElevenLabs agent (the default, simplest to wire) |
| REST | `/api/sessions`, `/api/library/*`, `/api/chats/*` | The app (reads go straight to Firestore under security rules) |

Every call, on any transport, is validated, executed, and written to `activity_log` with timing
and success or failure. Full diagram and design notes: [docs/architecture.md](docs/architecture.md).

## Tools

| Tool | What it does |
|---|---|
| `save_note` | Save a note or reminder; `remind_at` is ISO 8601. |
| `list_notes` | List notes and reminders. |
| `track_application` | Start tracking a job application (status defaults to `Applied`). |
| `update_application_status` | Move an application along (Interview, Offer, Rejected…) by company name. |
| `send_email` | Send a real email through Resend (or SMTP). |
| `get_activity_log` | Recent tool calls with timestamps, success or failure, and duration. |

The agent must **confirm before `send_email`**, must **never invent** addresses, dates, times or
prices, and **does not place orders or buy anything**. If a tool fails, the backend returns
`{"ok": false, "error": "..."}` and the agent says what went wrong. The failure also shows in red
in the activity log.

## Latency notes

- **Tool execution (server-side):** 1–2 ms for DB tools on SQLite, as measured in `activity_log.duration_ms`
  and shown on the dashboard. `send_email` is bound by the Resend API.
- **Dashboard freshness:** ≤ 2 s (it polls `/api/state`, one request for all four panels).
- **Voice round-trip (end of speech → reply):** _TODO: fill in from ElevenLabs call history after the production test._

## Run locally

**Backend** (Python 3.11+):

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # add RESEND_API_KEY to send real email
uvicorn main:app --reload --port 8000
```

Smoke test:

```bash
# tool calls need the shared secret + a session token (the app mints one per conversation)
curl -X POST localhost:8000/tools/save_note -H 'content-type: application/json' \
  -H "x-sabi-secret: $TOOL_SECRET" -H "x-sabi-session: $SESSION_TOKEN" \
  -d '{"text":"Restock pepper from Mile 12"}'
```

**Frontend:**

```bash
cd frontend
cp .env.example .env          # VITE_API_URL, VITE_ELEVENLABS_AGENT_ID
npm install && npm run dev    # http://localhost:5173
```

**Agent:**

```bash
# ElevenLabs can't reach localhost: deploy first, or tunnel (cloudflared tunnel --url localhost:8000)
python scripts/create_agent.py --backend-url https://YOUR-API            # webhook tools
python scripts/create_agent.py --backend-url https://YOUR-API --mode mcp # or as an MCP server
python scripts/create_agent.py --print-only                              # just print prompt + schemas
```

Then make the agent public in ElevenLabs (Agent → Security, or allowlist your Vercel domain)
so the "Talk to Sabi" button can connect.

## Deploy

- **Backend → Render:** `render.yaml` is a blueprint (New → Blueprint → this repo). It
  generates `TOOL_SECRET` and mounts a 1 GB disk at `/var/data` for SQLite. Persistent disks
  need a paid instance; on the free tier, drop the `disk` block and SQLite resets on each deploy.
  Set `RESEND_API_KEY`, `EMAIL_FROM`, and `CORS_ORIGINS=https://<your-app>.vercel.app`.
- **Frontend → Vercel:** set the root directory to `frontend` and set `VITE_API_URL` and `VITE_ELEVENLABS_AGENT_ID`.
- Re-run `scripts/create_agent.py --agent-id <id> --backend-url https://<render-url>` with the
  production `TOOL_SECRET` in `backend/.env`.

## Environment variables

| Var | Where | Purpose |
|---|---|---|
| `ELEVENLABS_API_KEY` | `backend/.env` (script only) | Create/update the agent |
| `ELEVENLABS_AGENT_ID` | `backend/.env` | Reference |
| `RESEND_API_KEY` / `EMAIL_FROM` | backend | Email via Resend (or `SMTP_HOST/PORT/USER/PASS`) |
| `DATABASE_URL` | backend | `sqlite:///./sabi.db` |
| `TOOL_SECRET` | backend + agent tool headers | Auth for `/tools/*` and `/mcp` |
| `CORS_ORIGINS` | backend | Comma-separated dashboard origins |
| `SEED_EXAMPLES` | backend | Seed example rows (labelled "Example") when empty |
| `VITE_API_URL`, `VITE_ELEVENLABS_AGENT_ID` | frontend | API base and agent for the voice button |

The repo holds no real keys, only `.env.example` files.

## Roadmap

The active build plan (auth + Firestore, chats, Google Workspace, shopping search, camera, PWA, scale testing) is in [docs/ROADMAP.md](docs/ROADMAP.md).

## What I'd build next

- **WhatsApp integration:** talk to Sabi from voice notes. That's where Nigerians already are.
- **Price alerts:** watch a product Sabi found and get pinged when it drops.
- **Multi-business tenancy:** auth, one agent per business, their own menu and prices for the agent to quote.
- **Yoruba, Igbo, Hausa:** plus code-switching between them and Pidgin mid-sentence.
- **Reminder delivery:** a scheduler that actually calls or messages you at `remind_at`.

## Repo layout

```
backend/   main.py (FastAPI + webhooks + MCP mount) · mcp_server.py · tools.py · db.py
frontend/  Vite + React + TS + Tailwind chat app (src/lib/useSabiChat.ts drives text/voice sessions)
scripts/   create_agent.py — provisions the ElevenLabs agent + tools via API
docs/      architecture.md
```

Built by Samuel Emeka (UNILAG EEE) for an ElevenLabs Full-Stack Engineer application.
