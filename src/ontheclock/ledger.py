"""A small SQLite ledger that outlives any one worker process.

It records three things the chaos eval and the talk care about:

* ``calls``: every billable drafting call, including calls whose answer
  was lost because the worker died mid-call. Spend is counted at call
  start, the way an API bills a request even if the client goes away.
* ``cache``: finished drafts keyed by an idempotency key, so a retried
  activity reuses an answer it already paid for.
* ``outbox``: reviewer notifications and escalations, keyed so that a
  retried activity cannot page a reviewer twice.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    request_id TEXT NOT NULL,
    cost_usd REAL NOT NULL,
    completed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS cache (
    key TEXT PRIMARY KEY,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
    key TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 1
);
"""


class Ledger:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    # --- drafting calls -------------------------------------------------
    def start_call(self, key: str, request_id: str, cost_usd: float) -> int:
        with self._lock, self._conn() as c:
            cur = c.execute(
                "INSERT INTO calls (key, request_id, cost_usd) VALUES (?, ?, ?)",
                (key, request_id, cost_usd),
            )
            return int(cur.lastrowid)

    def finish_call(self, call_id: int) -> None:
        with self._lock, self._conn() as c:
            c.execute("UPDATE calls SET completed = 1 WHERE id = ?", (call_id,))

    def cached(self, key: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT payload FROM cache WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def store(self, key: str, payload: dict) -> None:
        with self._lock, self._conn() as c:
            c.execute(
                "INSERT OR IGNORE INTO cache (key, payload) VALUES (?, ?)",
                (key, json.dumps(payload)),
            )

    # --- notifications --------------------------------------------------
    def send_once(self, key: str, request_id: str, kind: str, payload: dict) -> bool:
        """Record a notification. Returns False when this key was already sent."""
        with self._lock, self._conn() as c:
            cur = c.execute(
                "INSERT OR IGNORE INTO outbox (key, request_id, kind, payload) VALUES (?, ?, ?, ?)",
                (key, request_id, kind, json.dumps(payload)),
            )
            if cur.rowcount == 0:
                c.execute("UPDATE outbox SET attempts = attempts + 1 WHERE key = ?", (key,))
                return False
            return True

    def send_always(self, key: str, request_id: str, kind: str, payload: dict) -> None:
        """What a pipeline without an idempotency key does: every attempt sends."""
        with self._lock, self._conn() as c:
            c.execute(
                "INSERT INTO outbox (key, request_id, kind, payload) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET attempts = attempts + 1",
                (key, request_id, kind, json.dumps(payload)),
            )

    def requests_with_finished_draft(self) -> int:
        """How many requests have at least one drafting call that completed."""
        with self._conn() as c:
            return int(
                c.execute(
                    "SELECT COUNT(DISTINCT request_id) FROM calls WHERE completed = 1"
                ).fetchone()[0]
            )

    # --- reporting ------------------------------------------------------
    def totals(self) -> dict:
        with self._conn() as c:
            calls, spend = c.execute(
                "SELECT COUNT(*), COALESCE(SUM(cost_usd), 0) FROM calls"
            ).fetchone()
            lost = c.execute("SELECT COUNT(*) FROM calls WHERE completed = 0").fetchone()[0]
            needed = c.execute("SELECT COUNT(DISTINCT request_id) FROM calls").fetchone()[0]
            sends, attempts = c.execute(
                "SELECT COUNT(*), COALESCE(SUM(attempts), 0) FROM outbox"
            ).fetchone()
        return {
            "drafting_calls": calls,
            "requests_drafted": needed,
            "extra_calls": calls - needed,
            "calls_lost_mid_flight": lost,
            "spend_usd": round(spend, 6),
            "notifications": sends,
            "notification_attempts": attempts,
            "duplicate_notifications": attempts - sends,
        }

    def outbox(self) -> list[dict]:
        with self._conn() as c:
            rows = c.execute(
                "SELECT key, request_id, kind, payload, attempts FROM outbox"
            ).fetchall()
        return [
            {"key": k, "request_id": r, "kind": kd, "payload": json.loads(p), "attempts": a}
            for k, r, kd, p, a in rows
        ]
