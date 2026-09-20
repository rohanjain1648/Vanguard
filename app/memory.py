"""Durable facts (with embeddings for semantic recall) + rolling chat
history. No external vector DB — at single-user, low-thousands-of-rows
scale, brute-force cosine similarity in numpy is plenty fast and removes
a dependency."""
from __future__ import annotations

from datetime import datetime, timezone

import numpy as np

from app.agent.client import embed
from app.db import get_conn


def _to_blob(vector: list[float]) -> bytes:
    return np.asarray(vector, dtype=np.float32).tobytes()


def _from_blob(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)


def remember_fact(text: str, source: str = "chat") -> int:
    vector = embed(text)
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO memory_facts (text, embedding, source, created_at) VALUES (?, ?, ?, ?)",
            (text, _to_blob(vector), source, now),
        )
        return cur.lastrowid


def search_memory(query: str, k: int = 5) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT id, text, embedding FROM memory_facts").fetchall()
    if not rows:
        return []

    query_vec = np.asarray(embed(query), dtype=np.float32)
    query_norm = np.linalg.norm(query_vec) or 1e-8

    scored = []
    for row in rows:
        fact_vec = _from_blob(row["embedding"])
        fact_norm = np.linalg.norm(fact_vec) or 1e-8
        similarity = float(np.dot(query_vec, fact_vec) / (query_norm * fact_norm))
        scored.append((similarity, row["id"], row["text"]))

    scored.sort(key=lambda t: t[0], reverse=True)
    return [{"id": i, "text": t, "score": s} for s, i, t in scored[:k]]


def list_facts() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, text, source, created_at FROM memory_facts ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_fact(fact_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM memory_facts WHERE id = ?", (fact_id,))


def forget_all() -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM memory_facts")
        conn.execute("DELETE FROM conversations")


def add_message(session_id: str, role: str, content: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO conversations (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (session_id, role, content, now),
        )


def get_recent_messages(session_id: str, limit: int = 10) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT role, content FROM conversations
            WHERE session_id = ?
            ORDER BY id DESC LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]
