"""SQLite cache with TTL + snapshot history for signal trends.

Two tables:
  cache      — latest raw payload per (company, source), with fetched_at for TTL checks
  snapshots  — append-only numeric metric history, used to build trend series
               for signals that have no natural time dimension (e.g. job counts)
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from .config import DB_PATH

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (
    company_id TEXT NOT NULL,
    source     TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    payload    TEXT NOT NULL,
    PRIMARY KEY (company_id, source)
);
CREATE TABLE IF NOT EXISTS snapshots (
    company_id TEXT NOT NULL,
    source     TEXT NOT NULL,
    metric     TEXT NOT NULL,
    value      REAL NOT NULL,
    taken_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snapshots ON snapshots (company_id, source, metric, taken_at);
"""


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(_SCHEMA)


def get_cached(company_id: str, source: str, ttl_hours: float) -> dict | None:
    """Return the cached payload if it is fresher than the TTL, else None."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT fetched_at, payload FROM cache WHERE company_id=? AND source=?",
            (company_id, source),
        ).fetchone()
    if row is None:
        return None
    fetched_at = datetime.fromisoformat(row[0])
    if datetime.now(timezone.utc) - fetched_at > timedelta(hours=ttl_hours):
        return None
    return json.loads(row[1])


def set_cached(company_id: str, source: str, payload: dict) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cache (company_id, source, fetched_at, payload) VALUES (?,?,?,?)",
            (company_id, source, datetime.now(timezone.utc).isoformat(), json.dumps(payload)),
        )


def add_snapshot(company_id: str, source: str, metrics: dict[str, float | int | None]) -> None:
    """Record numeric metrics so trends accumulate across refreshes."""
    now = datetime.now(timezone.utc).isoformat()
    rows = [
        (company_id, source, k, float(v), now)
        for k, v in metrics.items()
        if isinstance(v, (int, float)) and not isinstance(v, bool)
    ]
    if rows:
        with _connect() as conn:
            conn.executemany(
                "INSERT INTO snapshots (company_id, source, metric, value, taken_at) VALUES (?,?,?,?,?)",
                rows,
            )


def get_snapshot_series(company_id: str, source: str, metric: str, limit: int = 30) -> list[float]:
    """Most recent snapshot values, oldest first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT value FROM snapshots WHERE company_id=? AND source=? AND metric=? "
            "ORDER BY taken_at DESC LIMIT ?",
            (company_id, source, metric, limit),
        ).fetchall()
    return [r[0] for r in reversed(rows)]


def clear_cache(company_id: str | None = None) -> None:
    with _connect() as conn:
        if company_id:
            conn.execute("DELETE FROM cache WHERE company_id=?", (company_id,))
        else:
            conn.execute("DELETE FROM cache")
