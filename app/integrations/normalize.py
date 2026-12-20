"""Composio payloads -> small, stable dicts. Every function is defensive:
tool responses vary by toolkit version, so we search a few known shapes and
return [] (never raise) when nothing matches."""
from __future__ import annotations

import re
from email.utils import parseaddr
from typing import Any

_LIST_KEYS = ("messages", "items", "issues", "events", "data", "results", "response_data", "matches")


def find_list(data: Any, depth: int = 0) -> list:
    if isinstance(data, list):
        return data
    if not isinstance(data, dict) or depth > 4:
        return []
    for key in _LIST_KEYS:
        if key in data:
            found = find_list(data[key], depth + 1)
            if found:
                return found
    for value in data.values():
        if isinstance(value, dict):
            found = find_list(value, depth + 1)
            if found:
                return found
    return []


def _first(d: dict, *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = d.get(key)
        if value not in (None, ""):
            return value
    return default


def _addr(value: Any) -> str:
    return parseaddr(str(value or ""))[1].lower()


def _addrs(value: Any) -> list[str]:
    if isinstance(value, list):
        return [a for a in (_addr(v) for v in value) if a]
    return [a for a in (_addr(p) for p in re.split(r"[,;]", str(value or ""))) if a]


def _int(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _attachments(m: dict) -> list[dict]:
    raw = m.get("attachmentList") or m.get("attachments") or []
    out = []
    for a in raw if isinstance(raw, list) else []:
        if not isinstance(a, dict):
            continue
        out.append({
            "id": str(_first(a, "attachmentId", "attachment_id", "id")),
            "filename": str(_first(a, "filename", "file_name", "name", default="attachment")),
            "mime": str(_first(a, "mimeType", "mime_type", default="application/octet-stream")),
            "size": _int(_first(a, "size", default=0)),
        })
    return out


def emails(data: Any) -> list[dict]:
    out = []
    for m in find_list(data):
        if not isinstance(m, dict):
            continue
        msg_id = _first(m, "messageId", "message_id", "id")
        if not msg_id:
            continue
        out.append({
            "id": str(msg_id),
            "thread_id": str(_first(m, "threadId", "thread_id", default=msg_id)),
            "from": _addr(_first(m, "sender", "from")),
            "to": _addrs(_first(m, "to", "recipient", default="")),
            "subject": str(_first(m, "subject", default="(no subject)")),
            "date_iso": str(_first(m, "messageTimestamp", "date", "internalDate", default="")),
            "text": str(_first(m, "messageText", "preview", "snippet", "body", default="")),
            "in_reply_to": str(_first(m, "inReplyTo", "in_reply_to", default="")),
            "attachments": _attachments(m),
        })
    return out


def _when(v: Any) -> str:
    if isinstance(v, dict):
        return str(v.get("dateTime") or v.get("date") or "")
    return str(v or "")


def events(data: Any) -> list[dict]:
    out = []
    for e in find_list(data):
        if not isinstance(e, dict) or not e.get("id"):
            continue
        attendees = e.get("attendees") or []
        out.append({
            "id": str(e["id"]),
            "title": str(_first(e, "summary", "title", default="(untitled)")),
            "start_iso": _when(e.get("start")),
            "end_iso": _when(e.get("end")),
            "attendees": [a.get("email", "").lower() for a in attendees if isinstance(a, dict) and a.get("email")],
            "description": str(e.get("description") or ""),
        })
    return out


def slack_messages(data: Any) -> list[dict]:
    out = []
    for m in find_list(data):
        if not isinstance(m, dict) or not m.get("text"):
            continue
        channel = m.get("channel")
        out.append({
            "id": str(_first(m, "ts", "id", default="")),
            "channel": str(channel.get("name", "") if isinstance(channel, dict) else channel or ""),
            "user": str(_first(m, "username", "user", default="")),
            "text": str(m["text"]),
            "permalink": str(m.get("permalink") or ""),
        })
    return out


def issues(data: Any) -> list[dict]:
    out = []
    for i in find_list(data):
        if not isinstance(i, dict) or not i.get("title"):
            continue
        out.append({
            "id": str(_first(i, "number", "id", "identifier")),
            "title": str(i["title"]),
            "body": str(_first(i, "body", "description", default="")),
            "url": str(_first(i, "html_url", "url", default="")),
            "state": str(_first(i, "state", default="open")),
        })
    return out


def teams(data: Any) -> list[dict]:
    return [{"id": str(t.get("id")), "name": str(_first(t, "name", "key"))}
            for t in find_list(data) if isinstance(t, dict) and t.get("id")]
