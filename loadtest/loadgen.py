"""Dependency-light load generator for Sabi (httpx + asyncio).

Each virtual user loops: pick a request from the traffic mix, send it, then sleep for
think-time. Reports throughput, error rate and latency percentiles per endpoint.

  python loadtest/loadgen.py --host http://localhost:8000 --users 200 --duration 40 --out loadtest/results/run.json

The same mix as locustfile.py (use Locust when you want its web UI / distributed workers).
Auth (Firestore backend): set SESSION_SIGNING_KEY (same as the server's) and the generator mints a
session token per simulated account (--accounts N), so load is spread across N users' data exactly
like production. SABI_TOOL_SECRET -> X-Sabi-Secret. Each virtual user fires ~1 tool call/s, far above
a real person, so start the target server with e.g. RATE_TOOLS_PER_MIN=100000 for throughput tests
(otherwise you're measuring the per-user rate limiter, which is its own test). App reads are no longer served by the backend
(browsers subscribe to Firestore directly), so the mix is tool calls only.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import statistics
import time
from collections import defaultdict

import httpx

try:  # only needed when minting session tokens
    import jwt
except ImportError:  # pragma: no cover
    jwt = None

NOTES = ["Restock pepper from Mile 12", "Pay shop rent", "Call Mama Tobi", "Supervisor meeting", "Buy 2 bags of rice"]
COMPANIES = ["Paystack", "Moniepoint", "Flutterwave", "Andela", "Interswitch"]


def note():
    return ("POST", "/tools/save_note", {"text": random.choice(NOTES), "remind_at": "2026-12-18T09:00:00+01:00"})


MIX = [  # (weight, factory) — the agent's real tool mix: mostly writes, some bounded reads
    (45, note),
    (25, lambda: ("POST", "/tools/list_notes", {})),
    (15, lambda: ("POST", "/tools/track_application", {"company": random.choice(COMPANIES), "role": "Engineer"})),
    (15, lambda: ("POST", "/tools/update_application_status", {"company": random.choice(COMPANIES), "status": "Interview"})),
]
WEIGHTS = [w for w, _ in MIX]


def pct(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    k = min(len(xs) - 1, max(0, int(round(p / 100 * len(xs) + 0.5)) - 1))
    return xs[k]


def mint(uid: str, key: str) -> str:
    now = int(time.time())
    return jwt.encode({"sub": uid, "chat": "loadtest", "jti": f"{uid}-{now}", "iat": now, "exp": now + 7200,
                       "iss": "sabi-backend", "aud": "sabi-tools"}, key, algorithm="HS256")


async def vuser(client, headers, stop_at, think, lat, errs, misses):
    await asyncio.sleep(random.random() * think)  # stagger start
    while time.perf_counter() < stop_at:
        method, path, body = random.choices(MIX, WEIGHTS)[0][1]()
        t0 = time.perf_counter()
        try:
            r = await client.request(method, path, json=body, headers=headers)
            ok = r.status_code == 200
            # 200 + ok:false is a business answer (e.g. "no application for Paystack yet"), not a failure.
            miss = ok and method != "GET" and not r.json().get("ok")
        except Exception:  # noqa: BLE001
            ok, miss = False, False
        lat[path].append((time.perf_counter() - t0) * 1000)
        if not ok:
            errs[path] += 1
        elif miss:
            misses[path] += 1
        await asyncio.sleep(random.uniform(think * 0.5, think * 1.5))


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="http://localhost:8000")
    ap.add_argument("--users", type=int, default=100)
    ap.add_argument("--duration", type=float, default=30)
    ap.add_argument("--think", type=float, default=1.0, help="mean seconds between a user's requests")
    ap.add_argument("--accounts", type=int, default=50, help="distinct simulated users (session tokens)")
    ap.add_argument("--out")
    a = ap.parse_args()

    base = {}
    if os.getenv("SABI_TOOL_SECRET"):
        base["x-sabi-secret"] = os.environ["SABI_TOOL_SECRET"]
    key = os.getenv("SESSION_SIGNING_KEY")
    if key and jwt is None:
        raise SystemExit("pip install pyjwt to mint session tokens")
    accounts = [{**base, "x-sabi-session": mint(f"loadtest-user-{i:05d}", key)} if key else base
                for i in range(max(1, a.accounts))]

    lat, errs, misses = defaultdict(list), defaultdict(int), defaultdict(int)
    limits = httpx.Limits(max_connections=a.users, max_keepalive_connections=a.users)
    async with httpx.AsyncClient(base_url=a.host, timeout=30, limits=limits) as client:
        start = time.perf_counter()
        stop_at = start + a.duration
        await asyncio.gather(*(vuser(client, accounts[i % len(accounts)], stop_at, a.think, lat, errs, misses) for i in range(a.users)))
        elapsed = time.perf_counter() - start

    rows = {}
    for path in sorted(lat, key=lambda p: -len(lat[p])) + ["ALL"]:
        xs = [x for v in lat.values() for x in v] if path == "ALL" else lat[path]
        e = sum(errs.values()) if path == "ALL" else errs[path]
        rows[path] = {
            "requests": len(xs), "rps": round(len(xs) / elapsed, 1), "errors": e,
            "error_rate": round(e / max(1, len(xs)) * 100, 2),
            "tool_ok_false": sum(misses.values()) if path == "ALL" else misses[path],
            "p50_ms": round(pct(xs, 50), 1), "p95_ms": round(pct(xs, 95), 1), "p99_ms": round(pct(xs, 99), 1),
            "max_ms": round(max(xs), 1), "mean_ms": round(statistics.fmean(xs), 1),
        }
    print(f"\nusers={a.users} duration={elapsed:.0f}s think={a.think}s host={a.host}")
    print(f"{'endpoint':28}{'req':>7}{'rps':>8}{'err%':>7}{'p50':>8}{'p95':>8}{'p99':>8}{'max':>8}")
    for p, r in rows.items():
        print(f"{p:28}{r['requests']:>7}{r['rps']:>8}{r['error_rate']:>7}{r['p50_ms']:>8}{r['p95_ms']:>8}{r['p99_ms']:>8}{r['max_ms']:>8}")
    if a.out:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(a.out, "w") as f:
            json.dump({"users": a.users, "accounts": a.accounts, "duration_s": round(elapsed, 1), "think_s": a.think, "host": a.host, "endpoints": rows}, f, indent=2)


if __name__ == "__main__":
    asyncio.run(main())
