"""Email-related skills. Only talk to GmailConnector, never the Gmail API
directly."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.connectors.gmail import GmailConnector
from app.skills.registry import register

_gmail = GmailConnector()


@register(
    name="list_new_emails",
    description="List new/recent emails, most recent first.",
    parameters={
        "type": "object",
        "properties": {
            "hours_back": {
                "type": "integer",
                "description": "How many hours back to look. Defaults to 24.",
            }
        },
    },
)
def list_new_emails(hours_back: int = 24) -> list[dict]:
    since = datetime.now(timezone.utc) - timedelta(hours=hours_back)
    return _gmail.list_new_messages(since)


@register(
    name="summarize_thread",
    description="Fetch the full text of an email thread so it can be summarized.",
    parameters={
        "type": "object",
        "properties": {"thread_id": {"type": "string"}},
        "required": ["thread_id"],
    },
)
def summarize_thread(thread_id: str) -> dict:
    return {"thread_id": thread_id, "text": _gmail.get_thread_text(thread_id)}


@register(
    name="draft_reply",
    description=(
        "Create a Gmail draft reply in the given thread. This NEVER sends the "
        "email — it only creates a draft for the human to review and send."
    ),
    parameters={
        "type": "object",
        "properties": {
            "thread_id": {"type": "string"},
            "body": {"type": "string", "description": "The reply body text."},
        },
        "required": ["thread_id", "body"],
    },
)
def draft_reply(thread_id: str, body: str) -> dict:
    draft_id = _gmail.create_draft(thread_id, body)
    return {"draft_id": draft_id, "thread_id": thread_id, "status": "draft_created"}
