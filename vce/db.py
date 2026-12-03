"""SQLite state (data/vce.db): sources, clips, posts. Base44 is the shared copy; this is the local ledger."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    title TEXT,
    rights_basis TEXT NOT NULL,
    campaign_id TEXT,
    video_path TEXT,
    transcript_path TEXT,
    duration REAL,
    status TEXT DEFAULT 'new',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS clips (
    clip_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    campaign_id TEXT,
    variant TEXT NOT NULL,
    start_sec REAL, end_sec REAL, duration_sec REAL,
    virality_score REAL,
    data TEXT,                 -- full candidate JSON (title, hook, hashtags, ...)
    render_path TEXT,
    render_url TEXT,
    status TEXT DEFAULT 'scored',
    account_handle TEXT,
    scheduled_at TEXT,
    publish_job_id TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS clips_status ON clips(status);
"""


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = config.ROOT / config.load()["project"]["db_path"]
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert(table: str, key: str, row: dict[str, Any]) -> None:
    """Insert, or update only the given columns if the row exists (partial updates are allowed)."""
    row = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in row.items()}
    with connect() as c:
        exists = c.execute(f"SELECT 1 FROM {table} WHERE {key}=?", (row[key],)).fetchone()
        if exists:
            sets = ", ".join(f"{col}=?" for col in row if col != key)
            if table == "clips":
                sets += ", updated_at=CURRENT_TIMESTAMP"
            c.execute(f"UPDATE {table} SET {sets} WHERE {key}=?",
                      [v for col, v in row.items() if col != key] + [row[key]])
        else:
            c.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})",
                      list(row.values()))


def get(table: str, key: str, value: str) -> dict[str, Any] | None:
    with connect() as c:
        r = c.execute(f"SELECT * FROM {table} WHERE {key}=?", (value,)).fetchone()
    return _row(r) if r else None


def query(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    with connect() as c:
        return [_row(r) for r in c.execute(sql, params).fetchall()]


def _row(r: sqlite3.Row) -> dict[str, Any]:
    d = dict(r)
    if d.get("data"):
        d["data"] = json.loads(d["data"])
    return d
