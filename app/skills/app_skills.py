"""Read skills over the founder's connected apps (via the Composio catalogue).
Every text field is truncated to MAX_TEXT so one huge email cannot flood the
model's context."""
from __future__ import annotations

import base64
import binascii
import os

from app.integrations import composio_gw, normalize, vision
from app.skills.registry import register

MAX_TEXT = 6000


def truncate(text: str, limit: int = MAX_TEXT) -> str:
    text = text or ""
    return text if len(text) <= limit else text[:limit] + " …[truncated]"


def _read(action: str, args: dict):
    res = composio_gw.run(action, args)
    if not res.ok:
        raise RuntimeError(f"{action} failed: {res.error}")
    return res.data


def _clip(items: list[dict], field: str = "text") -> list[dict]:
    for item in items:
        if field in item:
            item[field] = truncate(item[field])
    return items


@register(name="list_recent_emails", description="List the founder's recent emails (newest first).",
          parameters={"type": "object", "properties": {
              "hours_back": {"type": "integer", "description": "Default 24."},
              "query": {"type": "string", "description": "Optional Gmail search, e.g. 'from:acme.com'."}}})
def list_recent_emails(hours_back: int = 24, query: str | None = None) -> list[dict]:
    return _clip(normalize.emails(_read("email.list_recent", {"hours_back": hours_back, "query": query})))


@register(name="get_email_thread", description="Fetch all messages of an email thread.",
          parameters={"type": "object", "properties": {"thread_id": {"type": "string"}}, "required": ["thread_id"]})
def get_email_thread(thread_id: str) -> dict:
    return {"thread_id": thread_id, "messages": _clip(normalize.emails(_read("email.get_thread", {"thread_id": thread_id})))}


@register(name="list_upcoming_events", description="List calendar events in the next N hours.",
          parameters={"type": "object", "properties": {"hours_ahead": {"type": "integer", "description": "Default 72."}}})
def list_upcoming_events(hours_ahead: int = 72) -> list[dict]:
    return _clip(normalize.events(_read("calendar.list_events", {"hours_ahead": hours_ahead})), "description")


@register(name="list_slack_mentions", description="Search Slack messages that mention or DM the founder.",
          parameters={"type": "object", "properties": {"query": {"type": "string", "description": "Default 'to:me'."}}})
def list_slack_mentions(query: str | None = None) -> list[dict]:
    return _clip(normalize.slack_messages(_read("slack.list_mentions", {"query": query})))


@register(name="list_github_issues", description="List open issues in a GitHub repository (owner/name).",
          parameters={"type": "object", "properties": {"repo": {"type": "string"}, "since_hours": {"type": "integer"}},
                      "required": ["repo"]})
def list_github_issues(repo: str, since_hours: int = 72) -> list[dict]:
    return _clip(normalize.issues(_read("github.list_issues", {"repo": repo, "since_hours": since_hours})), "body")


def attachment_bytes(data) -> bytes | None:
    """GMAIL_GET_ATTACHMENT returns base64 under some key, or a downloaded file path."""
    if isinstance(data, dict):
        for key in ("data", "attachment_data", "content", "file", "file_path", "path", "attachment"):
            value = data.get(key)
            if isinstance(value, dict):
                found = attachment_bytes(value)
                if found:
                    return found
            if isinstance(value, str) and value:
                if os.path.isfile(value):
                    with open(value, "rb") as fh:
                        return fh.read()
                try:
                    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_" if "-" in value or "_" in value else None)
                except (binascii.Error, ValueError):
                    continue
    return None


@register(name="read_attachment",
          description="Read an email attachment (image or PDF) with the vision model and describe what matters.",
          parameters={"type": "object", "properties": {
              "message_id": {"type": "string"}, "attachment_id": {"type": "string"},
              "filename": {"type": "string"}, "mime": {"type": "string"}},
              "required": ["message_id", "attachment_id", "filename", "mime"]})
def read_attachment(message_id: str, attachment_id: str, filename: str, mime: str) -> dict:
    data = attachment_bytes(_read("email.get_attachment",
                                  {"message_id": message_id, "attachment_id": attachment_id, "filename": filename}))
    if not data:
        return {"filename": filename, "description": None, "note": "could not download attachment"}
    return {"filename": filename, "description": vision.describe_attachment(data, mime, filename)}
