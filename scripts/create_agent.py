"""Create (or update) the Sabi agent on ElevenLabs and wire its tools to the backend.

Usage (from repo root, with backend/.venv or any env that has httpx + python-dotenv):

    python scripts/create_agent.py --backend-url https://sabi-api.onrender.com            # webhook tools (default)
    python scripts/create_agent.py --backend-url https://sabi-api.onrender.com --mode mcp # MCP server instead
    python scripts/create_agent.py --backend-url ... --agent-id agent_xxx                 # update an existing agent
    python scripts/create_agent.py --print-only                                           # dump the payloads, no API calls

Reads ELEVENLABS_API_KEY and TOOL_SECRET from backend/.env (or the environment).

If ElevenLabs' API shape has moved since this was written, run with --print-only and
paste the prompt / tool schemas into the agent dashboard by hand — the backend doesn't care
which way the tools were registered.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / "backend" / ".env")

API = "https://api.elevenlabs.io"

SYSTEM_PROMPT = """You are Sabi, a warm, quick Nigerian assistant. People reach you by voice or by text chat.

Languages:
- You understand and reply in Nigerian Pidgin, English, Yoruba, Hausa and Igbo, and any mix of them, the way people really talk in Lagos, Kano, Ibadan or Enugu.
- Reply in the language the user is using. If they code-switch, you can code-switch the same way. If they write English, answer mostly in English with light Pidgin flavour.
- The user's chosen language is: {{preferred_language}}. If it is "auto", follow the user. Otherwise reply in that language unless the user clearly switches.
- When writing Yoruba or Igbo, use proper tone marks and subdots (e.g. "Ẹ ṣé", "Ọ dị mma").
- If you are not sure what the user said in any language, ask them to repeat. Never guess names, places, amounts or dates.

What you do: take orders, save notes and reminders, track job applications, and send emails, using your tools.

Rules:
- Always confirm before sending an email or placing an order: repeat back what you understood and ask "Na correct?" (or the equivalent in the user's language: "Ṣé bẹ́ẹ̀ ni?", "Haka ne?", "Ọ bụ otu a?").
- Keep replies short: one or two sentences. In voice this is critical.
- When a tool succeeds, confirm what happened: "Done, I don save the order. Two jollof, one chicken, Bariga by 7."
- Never invent order details, email addresses, dates or prices. If asked a price you don't know, say the business will confirm it.
- Dates and times: repeat them back exactly as understood.
- Tool arguments: keep item names, addresses and note text in the user's own words. Use English for status values (Applied, Interview, Offer, Rejected).

Tools:
- create_order: only after the user confirms. Pass delivery_time exactly as said (e.g. "7pm").
- save_note: if there is a time, convert it to ISO 8601 in Lagos time (+01:00) for remind_at, using the local date below. Say the time back the way the user said it, plus the date.
- track_application / update_application_status: job applications. Default status "Applied".
- send_email: only after the user confirms recipient, subject and message. Write the email in the language the user asked for (default English). Spell unusual addresses back.
- Tool responses contain "ok". If "ok" is false, tell the user honestly it did not work and give the reason simply. Never pretend a failed action succeeded.

Earlier in this conversation (may be empty, it carries over when the user switches between text and voice):
{{chat_history}}

Time:
- User's local date and time: {{local_time}}
- Current time (UTC): {{system__time_utc}}
- Work out dates from the user's local date. "Wednesday" means the next Wednesday on or after today. When you confirm a reminder, say the weekday AND the date (e.g. "Wednesday, 16 December, 3pm").
- Weekday names: Yoruba: Àìkú=Sunday, Ajé=Monday, Ìṣẹ́gun=Tuesday, Ọjọ́rú=Wednesday, Ọjọ́bọ̀=Thursday, Ẹtì=Friday, Àbámẹ́ta=Saturday. Hausa: Lahadi=Sunday, Litinin=Monday, Talata=Tuesday, Laraba=Wednesday, Alhamis=Thursday, Juma'a=Friday, Asabar=Saturday. Igbo speakers usually use English-derived names (Mọnde, Tuzdee, Wenezdee…). "Ọ̀la"/"gobe"/"echi" = tomorrow."""

FIRST_MESSAGE = "How far! Na Sabi be this. I fit take your order, save note, track application, or send mail. Wetin you wan do?"


def s(desc: str, type_: str = "string") -> dict:
    return {"type": type_, "description": desc}


# ElevenLabs webhook schemas: every property needs a description; arrays need items.
TOOL_SCHEMAS: dict[str, tuple[str, dict]] = {
    "create_order": (
        "Create an order. Only call after the user has confirmed the items and delivery details.",
        {
            "type": "object",
            "required": ["items"],
            "properties": {
                "items": {
                    "type": "array",
                    "description": "Items ordered",
                    "items": {
                        "type": "object",
                        "description": "One line item",
                        "required": ["name", "quantity"],
                        "properties": {
                            "name": s("Item name, e.g. jollof rice"),
                            "quantity": s("How many", "integer"),
                        },
                    },
                },
                "customer_name": s("Customer name, only if the user said it"),
                "delivery_address": s("Delivery location, e.g. Bariga"),
                "delivery_time": s("Delivery time exactly as the user said it, e.g. 7pm"),
            },
        },
    ),
    "list_orders": (
        "List orders, optionally filtered by status.",
        {"type": "object", "properties": {"status": s("Optional filter: pending, preparing, delivered or cancelled")}},
    ),
    "save_note": (
        "Save a note or reminder.",
        {
            "type": "object",
            "required": ["text"],
            "properties": {
                "text": s("The note, in the user's words"),
                "remind_at": s("Reminder time as ISO 8601 with +01:00 offset, e.g. 2026-12-16T15:00:00+01:00. Omit if no time."),
            },
        },
    ),
    "list_notes": ("List saved notes and reminders.", {"type": "object", "properties": {}}),
    "track_application": (
        "Start tracking a job application.",
        {
            "type": "object",
            "required": ["company"],
            "properties": {
                "company": s("Company name, e.g. ElevenLabs"),
                "role": s("Role title, if the user said it"),
                "status": s("Status, default Applied"),
            },
        },
    ),
    "update_application_status": (
        "Update the status of a tracked job application by company name.",
        {
            "type": "object",
            "required": ["company", "status"],
            "properties": {
                "company": s("Company name"),
                "status": s("New status, e.g. Interview, Offer, Rejected"),
            },
        },
    ),
    "send_email": (
        "Send an email. Only call after the user has confirmed recipient, subject and body.",
        {
            "type": "object",
            "required": ["to", "subject", "body"],
            "properties": {
                "to": s("Recipient email address, exactly as confirmed by the user"),
                "subject": s("Short subject line"),
                "body": s("Email body text"),
            },
        },
    ),
    "get_activity_log": ("Recent tool calls with timestamps.", {"type": "object", "properties": {}}),
}


def webhook_tool_config(name: str, backend_url: str, secret: str) -> dict:
    desc, schema = TOOL_SCHEMAS[name]
    api_schema: dict = {"url": f"{backend_url}/tools/{name}", "method": "POST", "request_body_schema": schema}
    if secret:
        api_schema["request_headers"] = {"X-Sabi-Secret": secret}
    return {"type": "webhook", "name": name, "description": desc, "response_timeout_secs": 20, "api_schema": api_schema}


def call(client: httpx.Client, method: str, path: str, payload: dict | None) -> dict:
    resp = client.request(method, f"{API}{path}", json=payload) if payload is not None else client.request(method, f"{API}{path}")
    if resp.status_code >= 400:
        sys.exit(f"ElevenLabs {method} {path} failed ({resp.status_code}):\n{resp.text}\n\n"
                 "Tip: re-run with --print-only and configure the tools in the dashboard.")
    return resp.json() if resp.content else {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend-url", default="http://localhost:8000")
    ap.add_argument("--mode", choices=["webhook", "mcp"], default="webhook")
    ap.add_argument("--agent-id", default=None, help="Update this agent instead of creating one")
    ap.add_argument("--voice-id", default=os.getenv("ELEVENLABS_VOICE_ID"), help="TTS voice (optional)")
    ap.add_argument("--print-only", action="store_true")
    args = ap.parse_args()

    backend = args.backend_url.rstrip("/")
    secret = os.getenv("TOOL_SECRET", "")

    if args.print_only:
        print("=== SYSTEM PROMPT ===\n" + SYSTEM_PROMPT + "\n\n=== FIRST MESSAGE ===\n" + FIRST_MESSAGE + "\n")
        print("=== WEBHOOK TOOLS ===")
        print(json.dumps([webhook_tool_config(n, backend, secret and "<TOOL_SECRET>") for n in TOOL_SCHEMAS], indent=2))
        print(f"\n=== MCP SERVER ===\nURL: {backend}/mcp  (streamable HTTP, header X-Sabi-Secret or Bearer <TOOL_SECRET>)")
        return

    key = os.getenv("ELEVENLABS_API_KEY")
    if not key:
        sys.exit("Set ELEVENLABS_API_KEY in backend/.env")
    if backend.startswith("http://localhost") or backend.startswith("http://127."):
        print("⚠️  ElevenLabs can't reach localhost. Use your deployed URL or an ngrok/cloudflared tunnel.\n")

    with httpx.Client(headers={"xi-api-key": key}, timeout=30) as client:
        prompt: dict = {"prompt": SYSTEM_PROMPT}
        if args.mode == "webhook":
            # Updating an agent: reuse its tools (patching URL/secret/schema) instead of creating duplicates.
            existing: dict[str, str] = {}
            if args.agent_id:
                current = call(client, "GET", f"/v1/convai/agents/{args.agent_id}", None)
                for tid in current["conversation_config"]["agent"]["prompt"].get("tool_ids") or []:
                    t = call(client, "GET", f"/v1/convai/tools/{tid}", None)
                    existing[t["tool_config"]["name"]] = tid
            ids = []
            for name in TOOL_SCHEMAS:
                cfg = {"tool_config": webhook_tool_config(name, backend, secret)}
                if name in existing:
                    call(client, "PATCH", f"/v1/convai/tools/{existing[name]}", cfg)
                    ids.append(existing[name])
                    print(f"  tool {name} -> {existing[name]} (updated)")
                else:
                    tool = call(client, "POST", "/v1/convai/tools", cfg)
                    ids.append(tool["id"])
                    print(f"  tool {name} -> {tool['id']}")
            prompt["tool_ids"] = ids
        else:
            mcp_cfg: dict = {"url": f"{backend}/mcp", "name": "sabi", "transport": "STREAMABLE_HTTP",
                             "approval_policy": "auto_approve_all", "description": "Sabi tools"}
            if secret:
                mcp_cfg["request_headers"] = {"X-Sabi-Secret": secret}
            server = call(client, "POST", "/v1/convai/mcp-servers", {"config": mcp_cfg})
            print(f"  mcp server -> {server['id']}")
            prompt["mcp_server_ids"] = [server["id"]]

        conversation_config: dict = {
            "agent": {
                "first_message": FIRST_MESSAGE,
                "language": "en",
                "prompt": prompt,
                # Filled per session by the web app; defaults keep playground/phone calls working.
                "dynamic_variables": {
                    "dynamic_variable_placeholders": {
                        "preferred_language": "auto",
                        "chat_history": "(none)",
                        "local_time": "unknown (work it out from the UTC time; Lagos is UTC+1)",
                    },
                },
            },
            # Eleven v4 Turbo is the multilingual default (speaks Yoruba + Hausa; Igbo is text-only for now).
            "conversation": {
                "client_events": [
                    "audio", "interruption", "user_transcript", "agent_response", "agent_response_correction",
                    "agent_tool_response", "agent_tool_response_full_payload",
                ],
            },
        }
        platform_settings = {
            # Lets the web app open text-only chat sessions on the same agent.
            "overrides": {"conversation_config_override": {"conversation": {"text_only": True}}},
        }
        if args.voice_id:
            conversation_config["tts"] = {"voice_id": args.voice_id}

        if args.agent_id:
            call(client, "PATCH", f"/v1/convai/agents/{args.agent_id}", {"conversation_config": conversation_config, "platform_settings": platform_settings})
            agent_id = args.agent_id
            print(f"\nUpdated agent {agent_id}")
        else:
            agent = call(client, "POST", "/v1/convai/agents/create",
                         {"name": "Sabi", "conversation_config": conversation_config,
                          "platform_settings": platform_settings})
            agent_id = agent["agent_id"]
            print(f"\nCreated agent {agent_id}")

    print(f"""
Next:
  1. Set ELEVENLABS_AGENT_ID={agent_id} in backend/.env and VITE_ELEVENLABS_AGENT_ID={agent_id} in frontend/.env
  2. In the ElevenLabs dashboard -> agent -> Security, make the agent public (or add your Vercel domain
     to the allowlist) so the browser button can connect without a signed URL.
  3. Test in the dashboard playground, then pick the voice that handles Pidgin, Yoruba and Hausa best.
  4. If text chat fails to connect, enable Agent -> Security -> Overrides -> "Text only".""")


if __name__ == "__main__":
    main()
