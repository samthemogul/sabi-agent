"""SQLite storage for Sabi.

Raw sqlite3 keeps the dependency surface tiny and the queries obvious.
Every connection is short-lived; SQLite handles concurrency fine at demo scale.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def _db_path() -> str:
    url = os.getenv("DATABASE_URL", "sqlite:///./sabi.db")
    if not url.startswith("sqlite:///"):
        raise RuntimeError("Only sqlite:/// DATABASE_URLs are supported")
    path = url.removeprefix("sqlite:///")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return path


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    items TEXT NOT NULL,              -- JSON list of {name, quantity}
    customer_name TEXT,
    delivery_address TEXT,
    delivery_time TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    is_example INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    remind_at TEXT,
    is_example INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company TEXT NOT NULL,
    role TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Applied',
    is_example INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS emails (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    provider_message_id TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tool TEXT NOT NULL,
    source TEXT NOT NULL,             -- mcp | webhook | rest | dashboard
    input_summary TEXT NOT NULL,
    success INTEGER NOT NULL,
    error TEXT,
    result TEXT,                      -- JSON tool result (for chat cards)
    duration_ms REAL,
    created_at TEXT NOT NULL
);
"""


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(_db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(activity_log)")}
        if "result" not in cols:  # migrate DBs created before chat cards existed
            conn.execute("ALTER TABLE activity_log ADD COLUMN result TEXT")


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    for key in ("items", "result"):
        if isinstance(d.get(key), str):
            d[key] = json.loads(d[key])
    for flag in ("success", "is_example"):
        if flag in d:
            d[flag] = bool(d[flag])
    return d
