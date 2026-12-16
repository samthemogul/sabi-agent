# Sabi: Roadmap & Build Plan

This is the working plan for turning Sabi from a single-user demo into a multi-user assistant that
Nigerians can install on their phones. If work stops part-way, start from **§1 Where we are** and the
first unchecked box in **§4 Phases**.

_Last updated: 16 Dec 2026 (Phase 1 done locally)_

---

## 1. Where we are

### Built and working (verified)
- **Backend** (`backend/`): FastAPI + SQLite. Each of the 8 tools is reachable three ways:
  - MCP at `/mcp` (streamable HTTP, stateless)
  - ElevenLabs webhooks at `/tools/{name}`
  - REST for the app (`/api/*`)
  - Every call goes through `tools.run_tool()`, which validates the input, runs the tool, and writes an
    `activity_log` row with timing, result and error.
  - `TOOL_SECRET` protects `/tools/*` and `/mcp`. Verified: 401 without it, 200 with it.
- **Frontend** (`frontend/`): React + TS + Vite + Tailwind.
  - Chat-first UI: Meta-AI style bubbles, one composer for text and mic, and a voice bar with an orb
    and mute/end controls.
  - Tool results render as cards inside the chat.
  - The Activity drawer has Orders / Notes / Applications / Log tabs.
  - Language picker: Auto, Pidgin, English, Yorùbá, Hausa, Igbo (Igbo is text-only).
  - The chat is kept in localStorage.
- **Agent**: ElevenLabs agent `agent_9101m9v05r3hf8cs8tjxma9b2gb7`, created and updated by
  `scripts/create_agent.py`.
  - `--agent-id` updates the agent in place and reuses its tools. Without it the script creates a new
    agent; re-running that way would duplicate the tools.
  - TTS model: `eleven_v4_turbo`. It speaks Yorùbá and Hausa. ElevenLabs does not list Igbo for TTS.
  - Dynamic variables: `preferred_language`, `chat_history`, `local_time`, `greeting`.
  - The text-only override is enabled, and the agent is public (no auth, no allowlist yet).
  - Natural greeting: text chats get an empty first message, so the agent waits for the user. Voice
    sessions get a short greeting that varies with time of day and language. The prompt bans
    capability lists and "how can I help?" endings.
- **Verified end to end against the live agent** (text sessions, over a Cloudflare tunnel):
  - Pidgin order: Sabi confirmed first, then `create_order` ran.
  - Yorùbá reminder: Ọjọ́rú was resolved to Wed 16 Dec, then `save_note` ran.
  - Hausa order: Sabi asked "Haka ne?", then `create_order` ran.
  - Text replies took 0.5–1.4 s; turns that call a tool took about 3–4 s.
- **Verified by the user (16 Dec)**: voice in the browser and a real email send through Resend.
- **Not yet verified**: MCP mode against ElevenLabs.

### Local dev setup
| Thing | How |
|---|---|
| Backend | `cd backend && .venv/bin/uvicorn main:app --reload --port 8000` |
| Frontend | `cd frontend && npx vite --port 5173` |
| Tunnel (so ElevenLabs can reach the local backend) | `cloudflared tunnel --url http://localhost:8000`. **The URL changes on every restart.** Then run `backend/.venv/bin/python scripts/create_agent.py --agent-id agent_9101m9v05r3hf8cs8tjxma9b2gb7 --backend-url <new-url>` |
| Secrets | `backend/.env` (`ELEVENLABS_API_KEY`, `RESEND_API_KEY`, `TOOL_SECRET`, `ELEVENLABS_AGENT_ID`) and `frontend/.env` (`VITE_API_URL`, `VITE_ELEVENLABS_AGENT_ID`). Both files are gitignored. |

### Known issues found so far
1. **Unbounded list queries**: `list_orders`, `list_notes` and `/api/state` return *every* row, so
   responses get slower as the data grows. This was the main cause of the load-test collapse (§3).
2. Each request opens a new SQLite connection. SQLite allows one writer at a time. There is one
   uvicorn process.
3. Dashboard `/api/*` has no auth. Anyone with the URL can read or change data.
4. The Resend sandbox can only send to the account owner's address until a domain is verified.
5. With `TOOL_SECRET` unset, a public tunnel is wide open. Keep it set.

---

## 2. Decisions made

| Topic | Decision | Why |
|---|---|---|
| Database | **Firestore** (Firebase) | Comes with Google sign-in, real-time listeners (no polling) and Google APIs in the same project, and scales without ops. Trade-off: weaker for ad-hoc analytics, which is fine at per-shop daily volumes. |
| Backend hosting | **Render** (user's choice) | Simple. Reaches Firestore with a service-account key stored as a Render **secret file**. Notes: the free tier sleeps (cold starts), and Render is outside Google's network, which adds latency. Plan for a paid instance with min 1 running. |
| Frontend hosting | Vercel | Unchanged. |
| Auth | Firebase Auth, Google sign-in | Needed for the Calendar/Docs/Sheets OAuth flow anyway. |
| Agent ↔ user identity | Signed short-lived **session token** passed as an ElevenLabs `secret__session_token` dynamic variable and bound to a **tool request header** | `secret__` variables never reach the LLM, and the client can't impersonate another user because the backend checks the signature. See §5.3. |
| Purchases | Sabi **finds and compares products and links out**. It never buys. | Handling payment credentials is a different product with a different risk profile. |
| Video | **Camera snapshots** sent into the conversation (`uploadFile` + `sendMultimodalMessage`), not a continuous video stream | ElevenLabs agents don't take a live video stream, as far as we can find. Snapshot-on-turn should feel close to live. Prototype it before claiming "real-time". |
| Load testing | `loadtest/loadgen.py` (httpx/asyncio); `loadtest/locustfile.py` kept for Locust | Locust couldn't be installed while pypi.org was unreachable. Both tools use the same traffic mix. |

---

## 3. Baseline performance (before the migration)

Setup: SQLite, one uvicorn process, MacBook (8 cores, 16 GB). The load generator ran on the same
machine. Traffic mix: 40% create_order, 25% save_note, 15% list_orders, 5% track_application,
15% `/api/state`. Each virtual user sends a request about once a second, roughly 10–20× a real
conversation's tool-call rate. Raw results: `loadtest/results/baseline_sqlite_u*.json`.

| Users | Throughput | p50 | p95 | p99 | Errors |
|---|---|---|---|---|---|
| 50 | 47 rps | 6 ms | 14 ms | 30 ms | 0% |
| 200 | 62 rps (saturated) | 428 ms | 5.6 s | 6.9 s | 0% |
| 500 | **25 rps (collapse)** | 18 s | 24 s | 26 s | 0.25% |

Causes: unbounded list queries over a growing table, one process, a new connection per request, and
SQLite's single writer.

**Targets after Phase 1 + Phase 7** (measured the same way, plus a run against the deployed Render
service):
- 500 users: p95 < 300 ms, error rate < 0.1%, and throughput rising with users, not collapsing.
- Find the breaking point and document it, along with which part breaks first.

---

## 4. Phases

Work through them in order. Each phase ends with a demo-able state and a README update.

### Phase 1: Foundation: auth, Firestore, per-user security, real-time ✅ (local, 16 Dec)
- [ ] Create the real Firebase project. **User action** (steps in §6). Until then everything runs on
      the emulators (`demo-sabi`).
- [x] Firebase emulators (`firebase.json`, `.firebaserc` → `demo-sabi`), Firestore + Auth.
- [x] Backend:
  - [x] `store.py`: user-scoped repository on Firestore **AsyncClient**, with one client per process.
        `tools.run_tool` is async end-to-end. `db.py` / SQLite removed.
  - [x] `auth.py`:
    - Firebase ID token verification → `current_user` dependency.
    - HS256 session tokens (`sub`, `chat`, `jti`, `exp`, `iss`, `aud`; algorithm pinned).
  - [x] `POST /api/sessions`, `GET /api/me`, `PATCH /api/orders/{id}` (owner-scoped).
  - [x] `/tools/*` requires `X-Sabi-Secret` + `X-Sabi-Session`. MCP requires the same (session as
        Bearer or header), passed to the tools via a contextvar.
  - [x] All lists bounded and paginated (`limit` ≤ 100 plus a cursor). Agent list tools default to 10
        rows with `has_more`.
  - [x] Multi-worker start command in `render.yaml` (`--workers $WEB_CONCURRENCY`).
- [x] `create_agent.py`:
  - `X-Sabi-Session` is bound to `{"variable_name": "secret__session_token"}`. **Verified accepted by
    the live API.**
  - Plain-language error handling: no "401" said to users.
- [x] Frontend:
  - Firebase JS SDK, Google sign-in screen, account menu with sign-out.
  - A session token is minted before each ElevenLabs session.
  - Activity drawer on Firestore `onSnapshot` (no polling), with offline cache.
  - Per-account chat storage key.
- [x] `firestore.rules` (owner-only reads; chats/messages client-writable with shape checks; business
      data backend-only; `integrations` never readable) + `firestore.indexes.json`.
- [x] Tests: **19 passing** (`backend/tests`, against the emulators). They cover auth, isolation,
      forged/`alg=none`/expired/missing tokens, validation logging, pagination, the fuzzy application
      lookup, MCP, and security rules exercised as real users.
- [x] **Done-when verified**:
  - Live agent + real session token → the order lands only in that user's namespace (tool 42 ms,
    tool turn 1.3 s, down from 3–4 s).
  - Forged token → 401, logged, nothing written, and Sabi tells the user it failed.
  - Browser: emulator Google sign-in → typed order → card in 2.4 s → drawer updates live.
- Follow-ups:
  - The JS bundle is 447 KB gzipped. Code-split in Phase 6.
  - Real-Firestore load test in Phase 7. The emulator isn't representative of production performance.

### Phase 2: Chats
- [ ] Data: `users/{uid}/chats/{chatId}` holds `title`, `pinned`, `folder`, `archived`,
      `createdAt`, `updatedAt`, `lastMessagePreview` and `language`. Messages live in
      `.../messages/{id}`.
- [ ] Sidebar (a drawer on mobile): new chat, list grouped Pinned / Today / Yesterday / Last 7 days /
      Older, folders, search by title and content, rename, pin, archive, delete (with undo).
- [ ] Auto-title each chat after the first exchange. Use a cheap LLM call on the backend, or the
      agent's first reply.
- [ ] Persist messages to Firestore as they arrive, so chats sync across devices. Retire the
      localStorage store (keep it only as an offline cache, see Phase 6).
- [ ] Opening an old chat sends its history as `chat_history` when a session starts.
- [ ] **Done when**: a chat started on a laptop continues on a phone with full context.

### Phase 3: Google Workspace + end-of-day report
- [ ] OAuth "Connect Google" flow, run on the **backend**. Scopes:
  - `calendar.events`
  - `drive.file` (only files the app creates; covers Docs and Sheets)
  - `documents`
  - `spreadsheets`
- [ ] Refresh tokens are **encrypted at rest** with `TOKEN_ENCRYPTION_KEY` and stored at
      `users/{uid}/integrations/google`. Users can disconnect, which revokes the token.
- [ ] New tools:
  - [ ] `create_calendar_event(title, start, end?, reminder_minutes?)`. `save_note` with
        `remind_at` offers to put it on the Calendar.
  - [ ] `create_doc(title, content_markdown)`: notes and long-form write-ups go to Google Docs.
  - [ ] `record_sale(items[{name, qty, unit_price}], payment_method?, customer?)`: writes to
        Firestore `sales` and appends a row to the user's **"Sabi – Sales <Month YYYY>"** Sheet,
        created on first use with a header row and formulas.
  - [ ] `get_sales_summary(date_from, date_to)`.
  - [ ] `end_of_day_report(date?)`:
    - Gathers the day's sales (totals, top items, payment mix), orders (by status), reminders done
      and pending, emails sent, and applications changed.
    - Compares with the previous day and the same weekday last week.
    - Writes a **Google Doc** (summary, tables, notes, next actions) and returns a short spoken
      summary plus the doc link.
    - Optional: email it to the user.
- [ ] Optional scheduled report: a daily trigger at a user-chosen time (Render cron job or Cloud
      Scheduler) that runs `end_of_day_report` and notifies the user (email, and push in Phase 6).
- [ ] Chat cards for each: an event card, a doc card with a link, a sale receipt card, a report card
      (totals + "Open report").
- [ ] Google verification: up to **100 test users** work in "Testing" mode with no review.
      `calendar.events` is a sensitive scope, so going public needs Google's OAuth verification
      (privacy policy page, domain, demo video). `drive.file` is the least-privilege option for
      Docs and Sheets.
- [ ] **Done when**: "Sell three plates of jollof at ₦2,500 cash" adds a Sheet row, and
      "Give me today's report" produces a Doc with correct totals.

### Phase 4: Web search, shopping, rich UI
- [ ] Search provider (needs a key; see §6):
  - Web: Tavily or Brave Search API.
  - Products: SerpAPI Google Shopping with `gl=ng` / `location=Nigeria`, which covers Jumia,
    Konga, Jiji, Slot and others with prices and images.
  - Don't scrape store sites (ToS).
- [ ] Tools:
  - [ ] `search_web(query)` → top results with title, snippet, URL and source. The agent must cite
        sources.
  - [ ] `search_products(query, max_price_ngn?, store?)` → normalised products: title, price (₦),
        store, image, rating, URL, delivery note.
  - [ ] Optionally `compare_products(ids)`.
- [ ] Cache search results (Firestore TTL docs or in-memory LRU, 15 min) to save cost and time.
- [ ] UI:
  - [ ] Product **carousel** cards: image, price, store badge, rating, "View on Jumia" button.
  - [ ] Web results as compact source chips with favicons.
  - [ ] Markdown rendering for agent text (lists, bold, links).
- [ ] **Multiple-choice replies**: an ElevenLabs **client tool** `show_options(question, options[],
      multi_select?)`.
  - The browser renders tappable chips. Tapping one sends the choice as a user message.
  - In voice mode the user can also just say the choice.
  - Uses: picking a product, confirming an order ("Yes, place am" / "Change am"), choosing a time
    slot.
- [ ] Purchase flow: Sabi searches, the user picks (chips or a carousel tap), Sabi confirms, then
      shows the store link. Optionally `save_note`/`create_order` to track it. Sabi **does not
      pay**.
- [ ] **Done when**: "I wan buy rechargeable fan under 40k" shows 3–6 real Nigerian listings as
      cards with a choice chip row, and picking one shows a clear link out.

### Phase 5: Camera ("show Sabi")
- [ ] Camera button. `getUserMedia({video})` shows a preview tile in the voice bar, with front/back
      switch on phones.
- [ ] On each user turn (voice or text) while the camera is on: grab a frame (JPEG, about 768 px,
      quality 0.7), call `uploadFile`, then `sendMultimodalMessage({text, fileIds})`. There's also a
      manual "📸 Look" button.
- [ ] Confirm the agent's LLM is vision-capable and pick the model in `create_agent.py`. Measure the
      added latency per frame.
- [ ] Use cases to demo: "How much this one go cost?" (product → `search_products`), reading a
      receipt or price list into `record_sale`, "Wetin be this?".
- [ ] Privacy: frames are sent only with a user turn, the camera indicator is always visible, and
      nothing is stored unless the user saves it.
- [ ] **Done when**: pointing the phone at a product and asking about it returns a correct answer and
      price search within about 3 s of finishing speaking. Write up honestly whether it feels "live".

### Phase 6: PWA (install on phone)
- [ ] `vite-plugin-pwa`: manifest (name, short_name "Sabi", theme colour, icons 192/512/maskable),
      iOS meta tags and splash screens.
- [ ] Service worker:
  - Cache the app shell.
  - Offline screen.
  - Queue typed messages while offline and send them on reconnect.
  - Firestore offline persistence.
- [ ] Install prompt (Android `beforeinstallprompt`; iOS "Add to Home Screen" hint).
- [ ] Mobile polish:
  - Safe areas and keyboard-aware composer.
  - Haptics on the mic button where supported.
  - Large tap targets.
  - Data-light mode (no auto images on slow connections).
- [ ] Web push for reminders and the end-of-day report (FCM). Note: iOS only allows push for
      installed PWAs.
- [ ] Lighthouse PWA and performance audit, with the score recorded in the README.
- [ ] README: add "Native app (Android/iOS) coming soon."
- [ ] **Done when**: it installs from Chrome on Android and Safari on iOS, opens offline to the shell,
      and a reminder push arrives.

### Phase 7: Scale, speed, hardening
- [ ] Re-run the load tests against the Firestore backend: same mix, 50/200/500/1000 users, locally
      and against Render. Add a stress test (ramp until failure) and a 30-minute soak test. Record
      the results in `loadtest/results/` and a README table, before vs after.
- [ ] Latency breakdown per voice turn: ASR end, LLM first token, tool start/end, TTS first audio.
      Use ElevenLabs conversation metadata plus our tool timings. Publish p50/p95.
- [ ] Optimisations:
  - [ ] Choose the agent LLM for speed (compare 2–3 models on the same scripted turns).
  - [ ] Keep tool responses small. Return only what the agent needs to say.
  - [ ] Put the Render region close to ElevenLabs' region. Keep min 1 instance warm (no cold
        starts).
  - [ ] HTTP keep-alive, reused Firestore and Google clients, gzip.
  - [ ] Run independent tool steps in parallel. Run Sheet appends in the background after the
        Firestore write is acknowledged.
- [ ] Rate limiting per uid and per IP: token bucket in memory per instance, plus a Firestore-backed
      daily cap for paid APIs (search, email).
- [ ] Observability: structured JSON logs with request ID and uid hash, an error tracker
      (Sentry), and a `/metrics` endpoint or Render metrics.
- [ ] Security pass:
  - Firestore rules tests.
  - Secret scanning.
  - CORS locked to the Vercel domain.
  - Agent allowlist restricted to the production domain (ElevenLabs → Security).
- [ ] CI (GitHub Actions): lint, typecheck, backend tests on the emulator, frontend build.

### Then: deploy & demo (from the original spec)
- [ ] Render (backend + secret file for the service account) and Vercel (frontend). Point the agent
      tools at the Render URL with `create_agent.py --agent-id … --backend-url …`.
- [ ] Choose the final voice: test Pidgin, Yorùbá and Hausa pronunciation in the playground.
- [ ] Record the 60-second demo. Fill in the README TODOs: live URL, video and latency numbers.

---

## 5. Design notes

### 5.1 Firestore data model
```
users/{uid}
  profile: displayName, email, photoURL, createdAt, preferredLanguage, businessName?, timezone
  integrations/google: encryptedRefreshToken, scopes[], connectedAt, sheetIds{YYYY-MM: id}
  chats/{chatId}: title, pinned, folder, archived, language, createdAt, updatedAt, lastMessagePreview
    messages/{msgId}: kind(text|tool|notice|options|products), role, text, via(text|voice),
                      tool?, ok?, result?, error?, createdAt
  orders/{id}: items[], customerName?, deliveryAddress?, deliveryTime?, status, chatId, createdAt, updatedAt
  sales/{id}: items[{name, qty, unitPrice}], total, currency:"NGN", paymentMethod?, day:"YYYY-MM-DD", createdAt
  notes/{id}: text, remindAt?, calendarEventId?, docId?, done, createdAt
  applications/{id}: company, role, status, createdAt, updatedAt
  reports/{YYYY-MM-DD}: totals{}, docId, docUrl, createdAt
  activity/{id}: tool, source, inputSummary, success, error?, result?, durationMs, chatId?, createdAt
```
- Everything lives under the user, so security rules are a single prefix check and there are no
  hot global collections.
- Day-keyed `sales.day` and `reports/{date}` keep end-of-day queries cheap: one equality filter.
- Consider sharded counters or a daily aggregate doc if one shop writes more than about 1 sale/s.

### 5.2 Request flows
- **App reads**: Firestore `onSnapshot`, straight from the browser under security rules. No backend
  hop and no polling.
- **App writes** (chat messages, chat metadata): Firestore client, under rules.
- **Business writes** (orders, sales and so on): only through backend tools, so they're validated,
  logged and rate-limited.
- **Agent tool call**: ElevenLabs calls `POST /tools/{name}` with headers `X-Sabi-Session` (bound
  to `secret__session_token`) and `X-Sabi-Secret`. The backend verifies both, resolves the uid,
  runs `run_tool`, writes Firestore, and the client sees the change through its listener.

### 5.3 Session token
- Format: compact JWT (HS256) `{sub: uid, chat: chatId, iat, exp: iat+2h, jti}` signed with
  `SESSION_SIGNING_KEY`. `jti` makes revocation possible later.
- Issued by `POST /api/sessions`, which needs a valid Firebase ID token.
- Why not pass the Firebase ID token itself? It expires after 1 h, and handing it to a third party
  widens its use. A purpose-bound, chat-scoped token is narrower.

### 5.4 Client tools (rendered in the browser)
- `show_options(question, options[], multi_select=false)` → chips. Returns "shown" immediately; the
  user's pick arrives as their next message.
- Possibly later: `open_link(url)` and `show_products(ids)` if server-side payload rendering isn't
  enough.

---

## 6. What the user needs to provide (and when)

| When | Item | Notes |
|---|---|---|
| Phase 1 | **Firebase project** | console.firebase.google.com → Add project. Enable **Authentication → Google**, create a **Firestore** database (production mode, region `europe-west1` or close to Render). Download a **service-account JSON** (Project settings → Service accounts → Generate key). It goes to Render as a secret file, **never committed**. Copy the web-app config into `frontend/.env` (`VITE_FIREBASE_*`). |
| Phase 3 | **Google OAuth client** | Same project → APIs & Services: enable Calendar, Docs, Sheets and Drive APIs. Set up the OAuth consent screen (External, Testing) and add test users. Create a Web OAuth client with redirect URI `https://<backend>/api/integrations/google/callback`. You'll get `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. |
| Phase 4 | **Search API keys** | Web: Tavily (`TAVILY_API_KEY`) or Brave (`BRAVE_API_KEY`). Shopping: SerpAPI (`SERPAPI_KEY`). These are paid, with free tiers. |
| Phase 6 | VAPID / FCM | From Firebase Cloud Messaging (same project). |
| Deploy | Render + Vercel accounts | Render paid instance recommended (no sleep). |
| Optional | Resend domain | Lets Sabi send mail to anyone, not only the account owner. |

New env vars (to be added to `.env.example` as each phase lands): `GOOGLE_APPLICATION_CREDENTIALS`,
`FIREBASE_PROJECT_ID`, `SESSION_SIGNING_KEY`, `TOKEN_ENCRYPTION_KEY`, `GOOGLE_CLIENT_ID`,
`GOOGLE_CLIENT_SECRET`, `TAVILY_API_KEY`/`BRAVE_API_KEY`, `SERPAPI_KEY`, `VITE_FIREBASE_*`.

---

## 7. Open questions / risks
- **Speech recognition for Yorùbá, Hausa and Igbo in voice mode**: text works well, but voice ASR
  quality hasn't been measured. Test with native speakers and real phone mics.
- **Igbo TTS**: not supported by ElevenLabs today. The voice will read Igbo with an accent. Keep Igbo
  marked "(text)" until that changes.
- **ElevenLabs concurrency and cost**: every chat, text or voice, is an agent conversation. Check the
  plan's concurrent-conversation limit and per-minute cost before inviting users. A text-only path
  that skips ElevenLabs (calling an LLM directly for typed chats) could cut cost a lot; decide
  after measuring.
- **Google verification timeline**: public launch with Calendar access needs OAuth verification,
  which can take weeks. The demo works with test users.
- **Render ↔ Firestore latency**: a cross-provider hop on every tool call. Measure it in Phase 7. If
  it's significant, revisit Cloud Run.
- **Shopping data freshness and accuracy**: show the "price as listed on <store>, may change" caveat.
