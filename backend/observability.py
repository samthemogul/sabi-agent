"""Request IDs, structured logs, Prometheus-style metrics and optional Sentry.

* Every request gets an id (incoming `X-Request-ID` or a new one), echoed in the response header and
  attached to every log line written while handling it.
* LOG_FORMAT=json switches logs to one JSON object per line (what Render's log search wants).
* /metrics serves per-worker counters and latency histograms in Prometheus text format. Protect it
  with METRICS_TOKEN (required in production; see main.py).
* SENTRY_DSN turns on error tracking (no PII: user ids are hashed, request bodies are not sent).
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import os
import time
import uuid
from collections import defaultdict

request_id: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

BUCKETS_MS = (5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000)


def uid_hash(uid: str | None) -> str | None:
    return hashlib.sha256(uid.encode()).hexdigest()[:12] if uid else None


# ---------------------------------------------------------------- logging


class _ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + f".{int(record.msecs):03d}Z",
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
            "rid": getattr(record, "request_id", "-"),
        }
        for k in ("http", "tool"):
            if hasattr(record, k):
                out[k] = getattr(record, k)
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


def setup_logging() -> None:
    root = logging.getLogger()
    root.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())
    handler = logging.StreamHandler()
    handler.addFilter(_ContextFilter())
    if os.getenv("LOG_FORMAT", "text").lower() == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"))
    root.handlers = [handler]


# ---------------------------------------------------------------- metrics


class Metrics:
    def __init__(self) -> None:
        self.counts: dict[tuple, int] = defaultdict(int)
        self.hist: dict[tuple, list[int]] = defaultdict(lambda: [0] * (len(BUCKETS_MS) + 1))
        self.sums: dict[tuple, float] = defaultdict(float)
        self.started = time.time()

    def observe(self, name: str, labels: tuple[tuple[str, str], ...], ms: float) -> None:
        self.counts[(name, labels)] += 1
        self.sums[(name, labels)] += ms
        h = self.hist[(name, labels)]
        for i, b in enumerate(BUCKETS_MS):
            if ms <= b:
                h[i] += 1
                break
        else:
            h[-1] += 1

    def render(self) -> str:
        lines = ["# Per-worker metrics (sum across workers in your scraper).",
                 f"sabi_uptime_seconds {time.time() - self.started:.0f}"]
        for (name, labels), n in sorted(self.counts.items()):
            lab = ",".join(f'{k}="{v}"' for k, v in labels)
            lines.append(f"sabi_{name}_total{{{lab}}} {n}")
            lines.append(f"sabi_{name}_ms_sum{{{lab}}} {self.sums[(name, labels)]:.1f}")
            cum = 0
            for i, b in enumerate(BUCKETS_MS):
                cum += self.hist[(name, labels)][i]
                lines.append(f'sabi_{name}_ms_bucket{{{lab},le="{b}"}} {cum}')
            lines.append(f'sabi_{name}_ms_bucket{{{lab},le="+Inf"}} {n}')
        return "\n".join(lines) + "\n"


metrics = Metrics()


def record_tool(tool: str, source: str, ok: bool, ms: float) -> None:
    metrics.observe("tool_calls", (("tool", tool), ("source", source), ("ok", "true" if ok else "false")), ms)


# ---------------------------------------------------------------- middleware


class RequestContext:
    """Pure ASGI middleware (safe with streaming/MCP responses): id, timing, access log, metrics."""

    def __init__(self, app) -> None:
        self.app = app
        self.log = logging.getLogger("sabi.http")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode()[:64]
        rid = incoming if incoming.replace("-", "").isalnum() else uuid.uuid4().hex[:16]
        token = request_id.set(rid)
        started = time.perf_counter()
        status = {"code": 500}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                message.setdefault("headers", [])
                message["headers"] = [*message["headers"], (b"x-request-id", rid.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            ms = (time.perf_counter() - started) * 1000
            route = scope.get("route")
            path = getattr(route, "path", None) or ("/mcp" if scope["path"].startswith("/mcp") else "other")
            if scope["method"] != "OPTIONS":
                metrics.observe("http_requests", (("route", path), ("method", scope["method"]), ("status", str(status["code"]))), ms)
                if path not in ("/health", "/metrics"):
                    self.log.info("%s %s %s %.1fms", scope["method"], path, status["code"], ms,
                                  extra={"http": {"method": scope["method"], "route": path, "status": status["code"], "ms": round(ms, 1)}})
            request_id.reset(token)


# ---------------------------------------------------------------- Sentry


def setup_sentry() -> bool:
    dsn = os.getenv("SENTRY_DSN")
    if not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover
        logging.getLogger("sabi").warning("SENTRY_DSN set but sentry-sdk isn't installed")
        return False

    def scrub(event, _hint):
        user = event.get("user") or {}
        if user.get("id"):
            event["user"] = {"id": uid_hash(user["id"])}
        req = event.get("request") or {}
        req.pop("data", None)
        for h in ("authorization", "x-sabi-secret", "x-sabi-session", "cookie"):
            (req.get("headers") or {}).pop(h, None)
        event["tags"] = {**(event.get("tags") or {}), "request_id": request_id.get()}
        return event

    sentry_sdk.init(dsn=dsn, send_default_pii=False, traces_sample_rate=float(os.getenv("SENTRY_TRACES", "0.05")),
                    environment=os.getenv("SENTRY_ENV", "production"), before_send=scrub)
    return True
