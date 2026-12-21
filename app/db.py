from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

from .config import settings
from .types import UserRow

_local = threading.local()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(
        settings.db_path,
        timeout=30,
        check_same_thread=False,
        isolation_level=None,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def get_conn() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = _connect()
        _local.conn = conn
    return conn


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    conn = get_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    else:
        conn.commit()


def close_conn() -> None:
    conn = getattr(_local, "conn", None)
    if conn is not None:
        conn.close()
        del _local.conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS user_tokens (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    token_enc BLOB NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    request_json TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    urls_count INTEGER NOT NULL DEFAULT 0,
    total INTEGER,
    done INTEGER NOT NULL DEFAULT 0,
    skipped INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    current TEXT NOT NULL DEFAULT '',
    error TEXT,
    logs_json TEXT NOT NULL DEFAULT '[]',
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL
);

CREATE INDEX IF NOT EXISTS idx_jobs_user_created ON jobs(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS user_settings (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    settings_json TEXT NOT NULL DEFAULT '{}',
    updated_at REAL NOT NULL
);
"""


def init_db() -> None:
    conn = get_conn()
    conn.executescript(SCHEMA)
    conn.commit()


def get_user_by_username(username: str) -> UserRow | None:
    row = get_conn().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    return cast("UserRow | None", row)


def get_user_by_id(user_id: int) -> UserRow | None:
    row = get_conn().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return cast("UserRow | None", row)


def list_users() -> list[UserRow]:
    rows = get_conn().execute("SELECT * FROM users ORDER BY id").fetchall()
    return [cast("UserRow", row) for row in rows]


def create_user(username: str, password_hash: str, is_admin: bool = False) -> UserRow:
    with transaction() as conn:
        cur = conn.execute(
            "INSERT INTO users(username, password_hash, is_admin, created_at) VALUES (?, ?, ?, ?)",
            (username, password_hash, int(is_admin), time.time()),
        )
        user_id = cur.lastrowid
    row = get_user_by_id(int(user_id))
    if row is None:
        raise RuntimeError("Не удалось создать пользователя")
    return row


def count_users() -> int:
    row = get_conn().execute("SELECT COUNT(*) AS c FROM users").fetchone()
    return int(row["c"])


def save_token(user_id: int, token_enc: bytes) -> None:
    with transaction() as conn:
        conn.execute(
            "INSERT INTO user_tokens(user_id, token_enc, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET token_enc=excluded.token_enc, updated_at=excluded.updated_at",
            (user_id, token_enc, time.time()),
        )


def load_token(user_id: int) -> bytes | None:
    row = get_conn().execute("SELECT token_enc FROM user_tokens WHERE user_id = ?", (user_id,)).fetchone()
    return bytes(row["token_enc"]) if row else None


def delete_token(user_id: int) -> None:
    with transaction() as conn:
        conn.execute("DELETE FROM user_tokens WHERE user_id = ?", (user_id,))


def save_user_settings(user_id: int, values: dict[str, Any]) -> None:
    with transaction() as conn:
        conn.execute(
            "INSERT INTO user_settings(user_id, settings_json, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET settings_json=excluded.settings_json, updated_at=excluded.updated_at",
            (user_id, json.dumps(values, ensure_ascii=False), time.time()),
        )


def load_user_settings(user_id: int) -> dict[str, Any]:
    row = get_conn().execute("SELECT settings_json FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        return {}
    try:
        value = json.loads(row["settings_json"])
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


def insert_job(job: dict[str, Any]) -> None:
    with transaction() as conn:
        conn.execute(
            """INSERT INTO jobs(
                id, user_id, status, request_json, title, urls_count, total, done, skipped, failed,
                current, error, logs_json, created_at, started_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                job["id"], job["user_id"], job["status"], job["request_json"], job["title"], job["urls_count"],
                job.get("total"), job["done"], job["skipped"], job["failed"], job["current"], job.get("error"),
                job["logs_json"], job["created_at"], job.get("started_at"), job.get("finished_at"),
            ),
        )


JOB_UPDATE_COLUMNS = frozenset(
    {
        "status", "total", "done", "skipped", "failed", "current",
        "error", "logs_json", "started_at", "finished_at",
    }
)


def update_job(job_id: str, values: dict[str, Any]) -> None:
    if not values:
        return
    unknown = set(values) - JOB_UPDATE_COLUMNS
    if unknown:
        raise ValueError(f"Неизвестные поля задачи: {', '.join(sorted(unknown))}")
    columns = ", ".join(f"{column}=?" for column in values)
    with transaction() as conn:
        conn.execute(f"UPDATE jobs SET {columns} WHERE id = ?", (*values.values(), job_id))


def get_job_row(job_id: str, user_id: int | None = None) -> sqlite3.Row | None:
    if user_id is not None:
        return get_conn().execute(
            "SELECT * FROM jobs WHERE id = ? AND user_id = ?", (job_id, user_id)
        ).fetchone()
    return get_conn().execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()


def list_job_rows(user_id: int, limit: int = 200) -> list[sqlite3.Row]:
    return list(
        get_conn().execute(
            "SELECT * FROM jobs WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    )


def delete_jobs(
    user_id: int,
    job_ids: list[str] | None = None,
    status: str | None = None,
    all_jobs: bool = False,
) -> int:
    clauses = ["user_id = ?"]
    params: list[Any] = [user_id]
    if not all_jobs:
        if job_ids:
            placeholders = ",".join("?" for _ in job_ids)
            clauses.append(f"id IN ({placeholders})")
            params.extend(job_ids)
        elif status:
            clauses.append("status = ?")
            params.append(status)
        else:
            clauses.append("status IN ('completed', 'failed', 'cancelled')")
    sql = f"DELETE FROM jobs WHERE {' AND '.join(clauses)}"
    with transaction() as conn:
        cur = conn.execute(sql, params)
        return int(cur.rowcount)


def recover_orphaned_jobs() -> int:
    rows = get_conn().execute(
        "SELECT id, logs_json FROM jobs WHERE status IN ('queued', 'running')"
    ).fetchall()
    if not rows:
        return 0
    now = time.time()
    line = f"[{time.strftime('%H:%M:%S')}] Задача прервана перезапуском сервиса"
    with transaction() as conn:
        for row in rows:
            try:
                logs = json.loads(row["logs_json"])
                if not isinstance(logs, list):
                    logs = []
            except (ValueError, TypeError):
                logs = []
            logs.append(line)
            conn.execute(
                "UPDATE jobs SET status = 'failed', error = ?, logs_json = ?, finished_at = ? WHERE id = ?",
                ("Сервис был перезапущен", json.dumps(logs, ensure_ascii=False), now, row["id"]),
            )
    return len(rows)


def prune_jobs(user_id: int, keep: int) -> int:
    rows = get_conn().execute(
        "SELECT id FROM jobs WHERE user_id = ? AND status IN ('completed', 'failed', 'cancelled') "
        "ORDER BY created_at DESC",
        (user_id,),
    ).fetchall()
    ids = [row["id"] for row in rows[max(0, keep):]]
    if not ids:
        return 0
    placeholders = ",".join("?" for _ in ids)
    with transaction() as conn:
        cur = conn.execute(f"DELETE FROM jobs WHERE id IN ({placeholders})", ids)
        return int(cur.rowcount)


def get_user_dir(user_id: int, username: str) -> Path:
    safe_name = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in username).strip("_") or str(user_id)
    path = settings.download_dir / f"u{user_id}_{safe_name}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_user_path(user_id: int, username: str, relative: str) -> Path:
    base = get_user_dir(user_id, username).resolve()
    relative = relative.strip().strip("/\\").lstrip("\ufeff")
    if not relative:
        return base
    candidate = (base / relative).resolve()
    if not candidate.is_relative_to(base):
        raise ValueError("Недопустимый путь")
    return candidate
