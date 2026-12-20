"""Watch targets: the companies and topics the world watcher follows."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from app.db import get_conn

KINDS = ("customer", "prospect", "competitor", "vendor", "investor", "topic")
STATUSES = ("suggested", "active", "muted")


def _row(r) -> dict:
    d = dict(r)
    d["domains"] = json.loads(d.pop("domains_json") or "[]")
    return d


def add(name: str, kind: str, query: str | None = None, domains: list[str] | None = None, origin: str = "manual",
        status: str = "active", reason: str | None = None) -> int:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO watch_targets (name, kind, query, domains_json, origin, status, reason, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (name.strip(), kind, query or f'"{name.strip()}"', json.dumps(domains or []), origin, status, reason,
             datetime.now(timezone.utc).isoformat()),
        )
        return cur.lastrowid


def get(target_id: int) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM watch_targets WHERE id = ?", (target_id,)).fetchone()
    return _row(row) if row else None


def list_targets(status: str | None = None) -> list[dict]:
    with get_conn() as conn:
        if status:
            rows = conn.execute("SELECT * FROM watch_targets WHERE status = ? ORDER BY name", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM watch_targets ORDER BY status, name").fetchall()
    return [_row(r) for r in rows]


def set_status(target_id: int, status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    with get_conn() as conn:
        conn.execute("UPDATE watch_targets SET status = ? WHERE id = ?", (status, target_id))


def upsert_suggestion(name: str, kind: str, reason: str, domains: list[str] | None = None) -> int | None:
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM watch_targets WHERE lower(name) = lower(?)", (name.strip(),)).fetchone()
    if exists:
        return None
    return add(name, kind, domains=domains, origin="suggested", status="suggested", reason=reason)


def recent_signals(target_id: int | None = None, limit: int = 30) -> list[dict]:
    sql = ("SELECT s.id, s.target_id, t.name AS target, s.url, s.title, s.snippet, s.judged_json, s.proposal_id, s.created_at"
           " FROM world_signals s JOIN watch_targets t ON t.id = s.target_id")
    args: tuple = ()
    if target_id:
        sql += " WHERE s.target_id = ?"
        args = (target_id,)
    sql += " ORDER BY s.id DESC LIMIT ?"
    with get_conn() as conn:
        rows = conn.execute(sql, args + (limit,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["judgement"] = json.loads(d.pop("judged_json") or "null")
        out.append(d)
    return out
