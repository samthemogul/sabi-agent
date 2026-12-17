"""Per-turn latency breakdown from ElevenLabs conversation history (p50/p95/n per stage).

    backend/.venv/bin/python scripts/latency_report.py --last 50            # this agent's recent conversations
    backend/.venv/bin/python scripts/latency_report.py --last 50 --json docs/latency.json

Stages come from each agent turn's `conversation_turn_metrics` (e.g. LLM time-to-first-byte,
time-to-first-sentence, TTS first byte, ASR trailing latency, and the end-to-end
`convai_ttf_response_since_user_message`) plus webhook tool latency from `tool_results`.
Voice and text-only sessions are reported separately: text skips ASR and TTS.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
from collections import defaultdict

import httpx
from dotenv import dotenv_values

API = "https://api.elevenlabs.io/v1/convai"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FRIENDLY = {
    "convai_ttf_response_since_user_message": "end-to-end: user done → first reply",
    "convai_asr_trailing_service_latency": "ASR: speech end → final transcript",
    "convai_llm_service_ttfb": "LLM: first token",
    "convai_llm_service_ttf_sentence": "LLM: first sentence",
    "convai_llm_service_tt_last_sentence": "LLM: last sentence",
    "convai_tts_service_ttfb": "TTS: first audio byte",
    "convai_ttf_audio_since_silence": "end-to-end (voice): silence → first audio",
    "convai_turn_silence_before_initiation": "turn-taking: silence before Sabi starts",
    "convai_turn_asr_latency": "ASR: turn transcript latency",
    "convai_llm_tool_request_generation_latency": "LLM: writing a tool call",
    "agents_llm_service_failed_attempts_latency": "LLM: time lost to a failed attempt",
    "agents_turn_llm_failure": "LLM: failed turn (retried)",
    "tool_latency": "tool call (as reported by ElevenLabs)",
}


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, round(p / 100 * len(xs) + 0.5) - 1))]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--last", type=int, default=50, help="how many recent conversations")
    ap.add_argument("--agent-id")
    ap.add_argument("--json", help="also write the table to this file")
    a = ap.parse_args()

    env = {**dotenv_values(os.path.join(ROOT, "backend/.env")), **os.environ}
    key = env.get("ELEVENLABS_API_KEY") or sys.exit("Set ELEVENLABS_API_KEY")
    agent = a.agent_id or env.get("ELEVENLABS_AGENT_ID") or dotenv_values(os.path.join(ROOT, "frontend/.env")).get("VITE_ELEVENLABS_AGENT_ID")
    h = {"xi-api-key": key}
    samples: dict[str, dict[str, list[float]]] = {"voice": defaultdict(list), "text": defaultdict(list)}
    seen = 0
    with httpx.Client(headers=h, timeout=30) as c:
        cursor = None
        while seen < a.last:
            params = {"agent_id": agent, "page_size": min(100, a.last - seen)}
            if cursor:
                params["cursor"] = cursor
            page = c.get(f"{API}/conversations", params=params).json()
            for conv in page.get("conversations", []):
                d = c.get(f"{API}/conversations/{conv['conversation_id']}").json()
                kind = "text" if (d.get("metadata") or {}).get("text_only") else "voice"
                for turn in d.get("transcript") or []:
                    for name, m in (((turn.get("conversation_turn_metrics") or {}).get("metrics")) or {}).items():
                        if isinstance(m, dict) and isinstance(m.get("elapsed_time"), (int, float)):
                            samples[kind][name].append(m["elapsed_time"] * 1000)
                    for tr in turn.get("tool_results") or []:
                        lat = tr.get("tool_latency_secs")
                        if isinstance(lat, (int, float)):
                            samples[kind]["tool_latency"].append(lat * 1000)
                seen += 1
            cursor = page.get("next_cursor")
            if not page.get("has_more") or not cursor:
                break

    table = {}
    print(f"\n{seen} conversations, agent {agent}\n")
    for kind in ("voice", "text"):
        rows = {n: xs for n, xs in samples[kind].items() if xs}
        if not rows:
            continue
        print(f"{kind.upper():<8}{'stage':<44}{'n':>5}{'p50 ms':>9}{'p95 ms':>9}{'mean':>8}")
        for name in sorted(rows, key=lambda n: statistics.median(rows[n])):
            xs = rows[name]
            r = {"n": len(xs), "p50_ms": round(pct(xs, 50)), "p95_ms": round(pct(xs, 95)), "mean_ms": round(statistics.fmean(xs))}
            table.setdefault(kind, {})[name] = r
            print(f"{'':<8}{FRIENDLY.get(name, name):<44}{r['n']:>5}{r['p50_ms']:>9}{r['p95_ms']:>9}{r['mean_ms']:>8}")
        print()
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"conversations": seen, "agent_id": agent, "stages": table}, f, indent=2)


if __name__ == "__main__":
    main()
