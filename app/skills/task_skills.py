"""Lightweight local todo skill — no external service needed."""
from __future__ import annotations

from datetime import datetime, timezone

from app.db import get_conn
from app.skills.registry import register


@register(
    name="create_task",
    description="Create a lightweight todo item.",
    parameters={
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "due": {"type": "string", "description": "Optional ISO-8601 due date/time."},
        },
        "required": ["text"],
    },
)
def create_task(text: str, due: str | None = None) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (text, due, created_at) VALUES (?, ?, ?)",
            (text, due, now),
        )
        return {"id": cur.lastrowid, "status": "created"}
