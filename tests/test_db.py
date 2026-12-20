import sqlite3

import pytest

from app import db
from app.config import settings

V2_TABLES = {
    "proposals", "feedback_events", "watch_targets", "world_signals", "voice_examples",
    "voice_style_cards", "voice_models", "voice_evals", "model_calls", "tavily_calls",
    "kv", "memory_facts", "conversations", "tasks",
}


def _tables() -> set[str]:
    with db.get_conn() as conn:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {r["name"] for r in rows}


def test_init_creates_v2_tables():
    assert V2_TABLES <= _tables()


def test_init_drops_v1_tables():
    with db.get_conn() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS triage_items (id INTEGER)")
        conn.execute("CREATE TABLE IF NOT EXISTS credentials (id INTEGER)")
    db.init_db()
    assert "triage_items" not in _tables()
    assert "credentials" not in _tables()


def test_kv_roundtrip():
    assert db.kv_get("missing", "dflt") == "dflt"
    db.kv_set("k", "v1")
    db.kv_set("k", "v2")
    assert db.kv_get("k") == "v2"


def test_world_signal_url_hash_unique():
    sql = "INSERT INTO world_signals (target_id, url_hash, url, title, created_at) VALUES (1, 'h', 'u', 't', 'now')"
    with db.get_conn() as conn:
        conn.execute(sql)
    with pytest.raises(sqlite3.IntegrityError):
        with db.get_conn() as conn:
            conn.execute(sql)


def test_settings_missing_lists_absent_keys(monkeypatch):
    from app.config import load_settings

    monkeypatch.delenv("TAVILY_API_KEY")
    s = load_settings()
    assert "TAVILY_API_KEY" in s.missing()
    assert settings.send_allowlist == ("judge-inbox@example.com",)
