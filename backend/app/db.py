"""SQLite storage: API response cache, spend log, small key/value meta, and past batches."""
from __future__ import annotations

import gzip
import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_cache (
    key TEXT PRIMARY KEY,
    endpoint TEXT NOT NULL,
    request_json TEXT NOT NULL,
    response_json TEXT NOT NULL,
    cost REAL NOT NULL DEFAULT 0,
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    day TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    cost REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_api_calls_day ON api_calls(day);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
-- One row per batch run. `result` is gzip(JSON) of the whole batch, so a past run reopens without any API call.
CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,              -- running | done | cancelled | failed | interrupted
    label TEXT NOT NULL DEFAULT '',
    pinned INTEGER NOT NULL DEFAULT 0,
    country_iso TEXT,
    location_name TEXT,
    language_code TEXT,
    language_name TEXT,
    rule TEXT NOT NULL,
    live INTEGER NOT NULL DEFAULT 0,
    url_count INTEGER NOT NULL DEFAULT 0,
    ok_count INTEGER NOT NULL DEFAULT 0,
    first_host TEXT,
    cost REAL NOT NULL DEFAULT 0,
    result BLOB
);
CREATE INDEX IF NOT EXISTS idx_batches_created ON batches(created_at);
"""

LIST_COLS = ("id, created_at, finished_at, status, label, pinned, country_iso, location_name, language_code, "
             "language_name, rule, live, url_count, ok_count, first_host, cost")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def cache_key(endpoint: str, body: Any) -> str:
    raw = endpoint + "|" + json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


class Database:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        if path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(SCHEMA)
            # A run that was in progress when the app stopped can't resume.
            self._conn.execute("UPDATE batches SET status = 'interrupted' WHERE status = 'running'")
            self._conn.commit()

    @staticmethod
    def now_iso() -> str:
        return utcnow().isoformat()

    def _exec(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def _all(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    # ---- cache -------------------------------------------------------------
    def cache_get(self, key: str, ttl_days: int) -> dict | None:
        rows = self._all("SELECT response_json, fetched_at FROM api_cache WHERE key = ?", (key,))
        if not rows:
            return None
        fetched_at = datetime.fromisoformat(rows[0]["fetched_at"])
        if utcnow() - fetched_at > timedelta(days=ttl_days):
            return None
        return {"response": json.loads(rows[0]["response_json"]), "fetched_at": rows[0]["fetched_at"]}

    def cache_put(self, key: str, endpoint: str, body: Any, response: dict, cost: float) -> str:
        fetched_at = self.now_iso()
        self._exec(
            "INSERT OR REPLACE INTO api_cache(key, endpoint, request_json, response_json, cost, fetched_at)"
            " VALUES (?,?,?,?,?,?)",
            (key, endpoint, json.dumps(body), json.dumps(response), cost, fetched_at),
        )
        return fetched_at

    # ---- spend -------------------------------------------------------------
    def log_call(self, endpoint: str, cost: float) -> None:
        now = utcnow()
        self._exec(
            "INSERT INTO api_calls(ts, day, endpoint, cost) VALUES (?,?,?,?)",
            (now.isoformat(), now.date().isoformat(), endpoint, cost),
        )

    def spend_today(self) -> float:
        rows = self._all(
            "SELECT COALESCE(SUM(cost), 0) AS s FROM api_calls WHERE day = ?", (utcnow().date().isoformat(),)
        )
        return float(rows[0]["s"])

    def spend_total(self) -> float:
        return float(self._all("SELECT COALESCE(SUM(cost), 0) AS s FROM api_calls")[0]["s"])

    # ---- meta --------------------------------------------------------------
    def meta_get(self, key: str) -> str | None:
        rows = self._all("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0]["value"] if rows else None

    def meta_set(self, key: str, value: str) -> None:
        self._exec("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))

    def meta_delete(self, key: str) -> None:
        self._exec("DELETE FROM meta WHERE key = ?", (key,))

    # ---- batches -----------------------------------------------------------
    def create_batch(self, fields: dict) -> int:
        fields = {"created_at": self.now_iso(), "status": "running", **fields}
        cols = ",".join(fields)
        cur = self._exec(f"INSERT INTO batches({cols}) VALUES ({','.join('?' * len(fields))})",
                         tuple(fields.values()))
        return int(cur.lastrowid)

    def finish_batch(self, batch_id: int, status: str, result: dict, ok_count: int, cost: float) -> None:
        blob = gzip.compress(json.dumps(result, separators=(",", ":")).encode(), 6)
        finished = None if status == "running" else self.now_iso()  # "running" = a checkpoint during the run
        self._exec("UPDATE batches SET status = ?, finished_at = ?, result = ?, ok_count = ?, cost = ? WHERE id = ?",
                   (status, finished, blob, ok_count, cost, batch_id))

    def update_batch(self, batch_id: int, **fields: Any) -> bool:
        if not fields:
            return True
        sets = ",".join(f"{k} = ?" for k in fields)
        return self._exec(f"UPDATE batches SET {sets} WHERE id = ?", (*fields.values(), batch_id)).rowcount > 0

    def batch_row(self, batch_id: int) -> dict | None:
        rows = self._all(f"SELECT {LIST_COLS} FROM batches WHERE id = ?", (batch_id,))
        return dict(rows[0]) if rows else None

    def batch_result(self, batch_id: int) -> dict | None:
        rows = self._all("SELECT result FROM batches WHERE id = ?", (batch_id,))
        if not rows or rows[0]["result"] is None:
            return None
        return json.loads(gzip.decompress(rows[0]["result"]))

    def list_batches(self, q: str = "", limit: int = 500) -> list[dict]:
        sql = f"SELECT {LIST_COLS} FROM batches WHERE 1=1"
        params: list[Any] = []
        if q.strip():
            sql += " AND (label LIKE ? OR first_host LIKE ? OR location_name LIKE ?)"
            params += [f"%{q.strip()}%"] * 3
        sql += " ORDER BY pinned DESC, created_at DESC, id DESC LIMIT ?"
        params.append(limit)
        return [dict(r) for r in self._all(sql, tuple(params))]

    def delete_batch(self, batch_id: int) -> bool:
        return self._exec("DELETE FROM batches WHERE id = ?", (batch_id,)).rowcount > 0
