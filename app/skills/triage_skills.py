"""The triage-mode structured-output skill. The scheduler runs the agent
loop with a prompt instructing it to call this for each actionable item it
finds among new emails/events — this is what the dashboard reads."""
from __future__ import annotations

from datetime import datetime, timezone

from app.db import get_conn
from app.skills.registry import register


@register(
    name="flag_item",
    description=(
        "Flag one actionable item (an email needing a reply, a calendar "
        "conflict, etc.) for the user's dashboard. Call this once per "
        "actionable item found — do not call it for items that don't need "
        "the user's attention."
    ),
    parameters={
        "type": "object",
        "properties": {
            "subject": {"type": "string"},
            "reason": {"type": "string", "description": "Why this needs attention."},
            "suggested_action": {"type": "string"},
            "draft_ref": {
                "type": "string",
                "description": "Optional reference (e.g. a draft_id from draft_reply).",
            },
        },
        "required": ["subject", "reason", "suggested_action"],
    },
)
def flag_item(
    subject: str, reason: str, suggested_action: str, draft_ref: str | None = None
) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO triage_items (created_at, subject, reason, suggested_action, draft_ref, status)
            VALUES (?, ?, ?, ?, ?, 'pending')
            """,
            (now, subject, reason, suggested_action, draft_ref),
        )
        return {"id": cur.lastrowid, "status": "flagged"}
