"""存储层：SQLite（WAL）+ JSON 载荷。

报告是 append-only 的：每次分析生成新版本，失败不覆盖历史。
这样"更新跟踪"落地时可以直接对比任意两个版本。
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any, Optional

from . import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    id            TEXT PRIMARY KEY,
    repo_key      TEXT NOT NULL,
    owner         TEXT,
    name          TEXT,
    base_commit   TEXT,
    branch        TEXT,
    commit_date   TEXT,
    created_at    TEXT NOT NULL,
    score         REAL,
    verdict       TEXT,
    tool_version  TEXT,
    ruleset_version TEXT,
    payload       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reports_repo ON reports(repo_key, created_at DESC);

CREATE TABLE IF NOT EXISTS ai_cache (
    key        TEXT PRIMARY KEY,
    payload    TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

_lock = threading.Lock()
_initialized = False


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init_db() -> None:
    global _initialized
    with _lock:
        if _initialized:
            return
        conn = _connect()
        try:
            conn.executescript(_SCHEMA)
            conn.commit()
        finally:
            conn.close()
        _initialized = True


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_report(report: dict[str, Any]) -> str:
    init_db()
    conn = _connect()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO reports (id, repo_key, owner, name, base_commit, branch,"
            " commit_date, created_at, score, verdict, tool_version, ruleset_version, payload)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                report["id"],
                report["repo"]["key"],
                report["repo"]["owner"],
                report["repo"]["name"],
                report["repo"]["base_commit"],
                report["repo"]["branch"],
                report["repo"]["commit_date"],
                report["created_at"],
                report["score"]["total"],
                report["score"]["verdict"],
                report["tool"]["version"],
                report["tool"]["ruleset_version"],
                json.dumps(report, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return report["id"]


def get_report(report_id: str) -> Optional[dict[str, Any]]:
    init_db()
    conn = _connect()
    try:
        row = conn.execute("SELECT payload FROM reports WHERE id = ?", (report_id,)).fetchone()
    finally:
        conn.close()
    return json.loads(row["payload"]) if row else None


def list_reports(limit: int = 20, repo_key: Optional[str] = None) -> list[dict[str, Any]]:
    init_db()
    conn = _connect()
    try:
        if repo_key:
            rows = conn.execute(
                "SELECT id, repo_key, base_commit, created_at, score, verdict FROM reports"
                " WHERE repo_key = ? ORDER BY created_at DESC LIMIT ?",
                (repo_key, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, repo_key, base_commit, created_at, score, verdict FROM reports"
                " ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def latest_commit(repo_key: str) -> Optional[str]:
    rows = list_reports(limit=1, repo_key=repo_key)
    return rows[0]["base_commit"] if rows else None


def ai_cache_get(key: str) -> Optional[dict[str, Any]]:
    init_db()
    conn = _connect()
    try:
        row = conn.execute("SELECT payload FROM ai_cache WHERE key = ?", (key,)).fetchone()
    finally:
        conn.close()
    return json.loads(row["payload"]) if row else None


def ai_cache_put(key: str, payload: dict[str, Any]) -> None:
    init_db()
    conn = _connect()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO ai_cache (key, payload, created_at) VALUES (?,?,?)",
            (key, json.dumps(payload, ensure_ascii=False), _now()),
        )
        conn.commit()
    finally:
        conn.close()