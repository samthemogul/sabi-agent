"""In-memory token buckets (per worker process).

Cheap first line of defence against loops and floods:
  * per user on agent tool calls  (a looping agent or a stolen session token)
  * per user on app API calls
  * per client IP on /api/* only (ElevenLabs calls /tools from a handful of shared IPs, so tools are
    never limited by IP)
Paid side effects also have Firestore-backed daily caps (SMS, email, research) that hold across
workers. With N workers the effective per-user rate is up to N times these numbers; that's fine
for abuse protection, and the daily caps are the hard limits.
"""

from __future__ import annotations

import os
import time
from collections import OrderedDict


class Buckets:
    def __init__(self, rate_per_min: float, burst: int, max_keys: int = 50_000):
        self.rate = rate_per_min / 60.0
        self.burst = float(burst)
        self.max_keys = max_keys
        self._b: OrderedDict[str, tuple[float, float]] = OrderedDict()  # key -> (tokens, last)

    def allow(self, key: str, cost: float = 1.0) -> tuple[bool, float]:
        """Take `cost` tokens. Returns (allowed, seconds until a token is available)."""
        now = time.monotonic()
        tokens, last = self._b.pop(key, (self.burst, now))
        tokens = min(self.burst, tokens + (now - last) * self.rate)
        ok = tokens >= cost
        if ok:
            tokens -= cost
        self._b[key] = (tokens, now)
        if len(self._b) > self.max_keys:  # drop least-recently-seen keys
            self._b.popitem(last=False)
        return ok, 0.0 if ok else (cost - tokens) / self.rate

    def reset(self) -> None:
        self._b.clear()


def _env(name: str, default: str) -> float:
    return float(os.getenv(name, default))


tool_calls = Buckets(_env("RATE_TOOLS_PER_MIN", "60"), int(_env("RATE_TOOLS_BURST", "20")))
api_calls = Buckets(_env("RATE_API_PER_MIN", "240"), int(_env("RATE_API_BURST", "60")))
api_ips = Buckets(_env("RATE_IP_PER_MIN", "600"), int(_env("RATE_IP_BURST", "120")))


def reset_all() -> None:
    for b in (tool_calls, api_calls, api_ips):
        b.reset()
