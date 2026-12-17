# Sabi: talk am, Sabi go do am

**Sabi** is an assistant for everyday Nigerians: traders, students, job seekers. You type, talk, or
switch on **live video** and show it what's around you, in Nigerian Pidgin, English, Yorùbá, Hausa
or Igbo. It saves notes and reminders (and notifies your phone when they're due), tracks job
applications, sends email and SMS, writes Google Docs, Sheets and Slides, and **researches the web**
on its own: it plans, searches, reads pages and comes back with real products, prices and store
links. Every action shows up as a card in the chat and lands in your **Library**.

It's a **PWA**: install it from the browser onto your phone's home screen. **A native Android / iOS
app is coming soon.**

- **Live demo:** _TODO: Vercel URL_
- **API:** _TODO: Render URL_ (`/health`, `/tools`, `/mcp`)
- **60-second video:** _TODO: link_

> "Remind me say I get supervisor meeting Wednesday 3pm."
> → *"Wednesday, 16 December, 3pm. I go remind you."* → it's in the Library, and your phone buzzes at 3pm.

## What it does

| | |
|---|---|
| **Text + voice, one agent** | One ElevenLabs agent. Typing opens a text-only session; the mic opens a voice session (WebRTC). Replies stream in token by token. The transcript carries over when you switch. |
| **Live video** | The video button opens a full-screen camera call. While you talk, the app keeps the last second or two of video uploaded. When your question needs eyes ("wetin be this?", "how much?", "read am"), Sabi looks and answers in about 2 s. |
| **Research agent** | "I wan buy rechargeable fan under 40k": the voice agent hands the task to a Claude research job (`claude-opus-5-5`) that plans subtasks, searches and reads the web, then shows a live card with the plan, sources, a product carousel ("Buy on Jumia ↗") and a summary with citations. Sabi never buys anything. |
| **Library** | Docs & notes, Reminders, Research, Applications, and an Activity log of every tool call. |
| **Connectors** | Google Workspace (Docs, Sheets, Slides, Calendar), email, SMS (Termii/Twilio), web research and reminder notifications. WhatsApp is coming soon. |
| **Chats** | Create, rename, pin, put in folders, archive, search. Chats sync across devices (Firestore). AI-written titles. |
| **Install & offline** | Installable PWA. The app shell works offline, chats and Library read from the offline cache, and messages typed offline are sent when the network returns. |

## Languages

| Language | Understands & writes | Speaks (ElevenLabs TTS) |
|---|---|---|
| Nigerian Pidgin | ✓ | ✓ (via English voices) |
| English | ✓ | ✓ |
| Yorùbá | ✓ | ✓ Eleven v3 / v4 |
| Hausa | ✓ | ✓ Eleven v3 / v4 |
| Igbo | ✓ | ✗ not in ElevenLabs' TTS list yet, so best in text chat |

The language picker sets `preferred_language` per session and sends a contextual update
mid-session. "Auto" follows whatever the user speaks.

## Why Pidgin (and Yorùbá, Hausa, Igbo)

Nigerian Pidgin has 75M+ speakers and is one of the most widely spoken languages in West Africa.
Voice AI barely serves it. Yet Nigerian small businesses already run on voice: WhatsApp voice
notes, phone calls, "call me when you reach". An assistant that understands *"abeg, remind me say I
get meeting by 7"*, and can look at the price tag you're holding, fits how people already work.

## Architecture

```
            ┌──────────── text / voice / live video (WebRTC) ────────────┐
Browser PWA ┤                                                            ElevenLabs Agent (ASR · LLM · TTS)
 (React)    └── Firestore (live listeners, offline cache) ◄──┐               │ webhook / MCP tools
                                                             │               ▼
                                                   FastAPI backend ── Claude research jobs (web search/fetch)
                                                             ├── Google Drive/Sheets/Calendar · Resend · Termii
                                                             └── Web Push scheduler (reminders)
```

There's one tool registry (`backend/tools.py`) and three ways in:

| Transport | Endpoint | Used by |
|---|---|---|
| ElevenLabs server tools (webhooks) | `POST /tools/{name}` | The ElevenLabs agent (default) |
| MCP (streamable HTTP, stateless) | `POST /mcp` | ElevenLabs MCP integration, Claude Desktop, any MCP client |
| REST | `/api/*` | The app. Reads go straight to Firestore under security rules |

Tool calls carry two credentials: a shared secret, and a short-lived signed **session token** bound
to one user and one chat. The token is passed as a `secret__` dynamic variable, so it goes into the
tool request header and never into the LLM prompt. Every call is validated, executed and logged to
the user's activity log with timing. More detail: [docs/architecture.md](docs/architecture.md).

## Tools

| Tool | What it does |
|---|---|
| `save_note` / `list_notes` | Notes and reminders (`remind_at` ISO 8601, Lagos time). Reminders are pushed to your devices when due. |
| `track_application` / `update_application_status` | Job applications, Applied → Interview → Offer… |
| `send_email` / `send_sms` | Real email (Resend/SMTP) and SMS (Termii/Twilio, Nigerian numbers normalised, daily cap). Always confirmed first. |
| `create_doc` / `create_sheet` / `create_slides` | Sabi writes the content; it's saved to your Google Drive (`drive.file` scope). |
| `search_drive` / `read_drive_file` | Find and read the user's own Drive files (Docs, every tab of a Sheet, Slides, text). |
| `edit_doc` / `edit_sheet` | Edit the user's Doc (append, replace wording, rewrite) or Sheet (append rows, update cells), only after they confirm. Undo via Version history. |
| `create_calendar_event` | Google Calendar, after confirmation. |
| `end_of_day_report` | A digest of your day: reminders done, missed and tomorrow; notes; applications; messages; files. |
| `research` | Starts a background web-research job (plan → search → read → products → summary). |
| `look_at_camera` | Client tool: during live video, attaches the latest camera frames. |
| `get_activity_log` | Recent tool calls with timing and success or failure. |

Sabi must **confirm before email, SMS and calendar events**, must **never invent** addresses, dates,
times or prices, and **does not place orders or buy anything**. If a tool fails, the backend
returns `{"ok": false, "error": "..."}` and Sabi explains it in plain words.

## Performance

**Voice turn latency** (60 real conversations; `scripts/latency_report.py` reads ElevenLabs turn metrics):

| Stage | p50 | p95 |
|---|---|---|
| Turn-taking (waiting for you to finish) | 325 ms | 899 ms |
| Speech recognition | 33 ms | 54 ms |
| LLM first sentence (gpt-5.4-mini) | 536 ms | 982 ms |
| TTS first audio | 64 ms | 93 ms |
| **You stop talking → Sabi's voice starts** | **967 ms** | **1.97 s** |

**Backend load** (4 workers, Firestore emulator, 0% errors at every level, up to 1000 users):

| Users | rps | p95 | Same mix on the old SQLite backend |
|---|---|---|---|
| 200 | 189 | 12 ms | 62 rps, p95 5.6 s |
| 300 | 282 (peak) | 46 ms | — |
| 500 | 247 | 2.95 s | collapsed (p95 24 s) |

Above about 280 rps the local Firestore *emulator* is the bottleneck, not the API (workers stay under 70%
CPU and about 62 MB each). Production numbers on Render + Firestore: see [the roadmap](docs/ROADMAP.md).

**App:**
- The first screen is about 105 KB gzipped. The rest loads lazily and is precached for offline.
- Lighthouse mobile: Performance 87 · Accessibility 100 · Best Practices 100 · SEO 100.
- Text replies stream with the first token in about 0.9 s.
- Live video answers in about 1.6–2.1 s.

**Hardening:**
- Per-user and per-IP rate limits, plus daily caps on SMS, email and research.
- Request IDs and JSON logs, `/metrics`, optional Sentry.
- CI: tests on the emulators, lint, typecheck, build and a secret scan.

## Install on your phone

- **Android (Chrome):** open the site and tap **Install Sabi** in the sidebar (or ⋮ → Install app).
- **iPhone (Safari):** Share → **Add to Home Screen**. On iOS, notifications only work in the
  installed app.
- Turn on **Reminder notifications** in Connectors.

**A native Android / iOS app is coming soon.**

## Run locally

Needs Python 3.11+, Node 20+, and the Firebase CLI (for the emulators).

```bash
firebase emulators:start --only auth,firestore --project demo-sabi   # Firestore :8080, Auth :9099

cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # see the comments inside; everything optional has a safe default
python ../scripts/gen_vapid.py >> .env   # web push keys (optional)
uvicorn main:app --reload --port 8000

cd ../frontend
cp .env.example .env          # VITE_API_URL, VITE_ELEVENLABS_AGENT_ID, VITE_USE_EMULATORS=true
npm install && npm run dev    # http://localhost:5173
```

**Agent** (ElevenLabs can't reach localhost, so tunnel first: `cloudflared tunnel --url localhost:8000`):

```bash
python scripts/create_agent.py --backend-url https://YOUR-TUNNEL-OR-API              # create
python scripts/create_agent.py --backend-url https://YOUR-API --agent-id agent_xxx  # update in place
python scripts/create_agent.py --print-only                                         # print prompt + schemas
```

**Tests:** `cd backend && .venv/bin/pytest` (64 tests against the emulators; Google, SMS, Claude
and push are mocked).

## Deploy

- **Backend → Render:** `render.yaml` is a blueprint. It generates `TOOL_SECRET` and
  `SESSION_SIGNING_KEY`. Add the Firebase service-account JSON as a secret file, then set the
  keys listed below.
- **Frontend → Vercel:** set the root directory to `frontend`. Set `VITE_API_URL`,
  `VITE_ELEVENLABS_AGENT_ID` and the `VITE_FIREBASE_*` config.
- Re-run `scripts/create_agent.py --agent-id <id> --backend-url https://<render-url>`.

## Environment variables

| Var | Purpose |
|---|---|
| `ELEVENLABS_API_KEY`, `ELEVENLABS_LLM` | Create or update the agent (script only) |
| `FIREBASE_PROJECT_ID`, `GOOGLE_APPLICATION_CREDENTIALS` | Firestore and Auth (Admin SDK) |
| `TOOL_SECRET`, `SESSION_SIGNING_KEY` | Tool-call auth |
| `RESEND_API_KEY`, `EMAIL_FROM` | Email |
| `SMS_PROVIDER`, `TERMII_API_KEY`, `TERMII_SENDER_ID` | SMS |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `TOKEN_ENCRYPTION_KEY` | Google Workspace |
| `ANTHROPIC_API_KEY`, `RESEARCH_MODEL`, `TITLE_MODEL` | Research agent and chat titles |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | Reminder push notifications |
| `CORS_ORIGINS`, `PUBLIC_API_URL`, `FRONTEND_URL` | URLs |

The repo holds no real keys, only `.env.example` files.

## Roadmap

The phase-by-phase build log and what's next (scale testing, deploy, native app) is in
[docs/ROADMAP.md](docs/ROADMAP.md).

## Repo layout

```
backend/   main.py (API + webhooks + MCP) · tools.py · workspace_tools.py · research.py · push.py
           google_workspace.py · builders.py · store.py (Firestore) · auth.py · tests/
frontend/  Vite + React + TS + Tailwind PWA (src/lib/useSabiChat.ts drives text, voice and live video)
scripts/   create_agent.py (provisions the ElevenLabs agent and tools) · gen_vapid.py
loadtest/  loadgen.py · locustfile.py · results/
docs/      ROADMAP.md · architecture.md
```

Built by Samuel Emeka (UNILAG EEE) for an ElevenLabs Full-Stack Engineer application.
