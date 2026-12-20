"""SQLite access. One short-lived connection per operation — the simplest
safe approach for a single-user app shared between FastAPI handlers and the
APScheduler thread."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import settings

V1_TABLES_TO_DROP = ("credentials", "triage_items", "scheduler_state")

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS memory_facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, embedding BLOB NOT NULL,
    source TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, role TEXT NOT NULL,
    content TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, due TEXT,
    done INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    source TEXT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    why TEXT NOT NULL,
    citations_json TEXT NOT NULL DEFAULT '[]',
    toolkit_action TEXT,
    arguments_json TEXT,
    draft_text TEXT,
    preview_text TEXT,
    context_text TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    edited_arguments_json TEXT,
    edited_draft_text TEXT,
    result_json TEXT,
    voice_version TEXT,
    seed INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_proposals_status ON proposals(status, created_at);

CREATE TABLE IF NOT EXISTS feedback_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, proposal_id INTEGER NOT NULL, decision TEXT NOT NULL,
    reason TEXT, actor TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS watch_targets (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL,
    query TEXT NOT NULL, domains_json TEXT NOT NULL DEFAULT '[]', origin TEXT NOT NULL,
    status TEXT NOT NULL, reason TEXT, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS world_signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT, target_id INTEGER NOT NULL,
    url_hash TEXT NOT NULL UNIQUE, url TEXT NOT NULL, title TEXT NOT NULL, snippet TEXT,
    extracted_text TEXT, published_hint TEXT, judged_json TEXT, proposal_id INTEGER,
    created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS voice_examples (
    id INTEGER PRIMARY KEY AUTOINCREMENT, dataset TEXT NOT NULL, key TEXT NOT NULL,
    context TEXT NOT NULL, reply TEXT NOT NULL, source TEXT NOT NULL, split TEXT NOT NULL,
    embedding BLOB, created_at TEXT NOT NULL, UNIQUE(dataset, key));

CREATE TABLE IF NOT EXISTS voice_style_cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT, dataset TEXT NOT NULL, version INTEGER NOT NULL,
    text TEXT NOT NULL, n_examples INTEGER NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS voice_models (
    id INTEGER PRIMARY KEY AUTOINCREMENT, dataset TEXT NOT NULL, job_id TEXT, base_model TEXT NOT NULL,
    status TEXT NOT NULL, file_id TEXT, fine_tuned_model TEXT, endpoint_model TEXT,
    events_json TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS voice_evals (
    id INTEGER PRIMARY KEY AUTOINCREMENT, dataset TEXT NOT NULL, run_id TEXT NOT NULL,
    candidate TEXT NOT NULL, n INTEGER NOT NULL, cosine_mean REAL, judge_mean REAL,
    length_ratio_mean REAL, signoff_match_rate REAL, details_json TEXT, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS model_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, model TEXT NOT NULL,
    prompt_tokens INTEGER, completion_tokens INTEGER, latency_ms INTEGER, ok INTEGER NOT NULL,
    created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS tavily_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, credits_est INTEGER NOT NULL,
    created_at TEXT NOT NULL);
"""


def init_db() -> None:
    Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)
    with get_conn() as conn:
        for table in V1_TABLES_TO_DROP:
            conn.execute(f"DROP TABLE IF EXISTS {table}")
        conn.executescript(SCHEMA)


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(settings.db_path, check_same_thread=False, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def kv_get(key: str, default: str | None = None) -> str | None:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def kv_set(key: str, value: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
