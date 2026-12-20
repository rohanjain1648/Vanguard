"""Capability catalogue: our stable action names -> Composio tool slugs.

The model and proposals only ever see OUR action names and simple argument
shapes; this file is the single place that knows Composio slugs and argument
names, so slug drift is a one-file fix (and scripts/verify_composio.py checks
every slug against the live catalogue)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Literal


@dataclass(frozen=True)
class Action:
    name: str
    toolkit: str
    slug: str
    kind: Literal["read", "write"]
    description: str
    params: dict
    to_composio: Callable[[dict], dict]
    preview: Callable[[dict], str] | None = None


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required}


S, I = {"type": "string"}, {"type": "integer"}
LIST_S = {"type": "array", "items": {"type": "string"}}


def _after_epoch(hours_back: int) -> int:
    return int((datetime.now(timezone.utc) - timedelta(hours=hours_back)).timestamp())


def _iso_now_plus(hours: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat().replace("+00:00", "Z")


def _split_repo(repo: str) -> tuple[str, str]:
    owner, _, name = (repo or "").partition("/")
    return owner, name


def _duration(start_iso: str, end_iso: str) -> tuple[int, int]:
    try:
        start = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
        end = datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
        minutes = max(int((end - start).total_seconds() // 60), 15)
    except (ValueError, AttributeError):
        minutes = 30
    return minutes // 60, minutes % 60


def _email_args(a: dict) -> dict:
    to = a.get("to") or []
    out = {"recipient_email": to[0] if to else "", "subject": a.get("subject", ""), "body": a.get("body", "")}
    if len(to) > 1:
        out["extra_recipients"] = to[1:]
    if a.get("thread_id"):
        out["thread_id"] = a["thread_id"]
    return out


def _event_args(a: dict) -> dict:
    hours, minutes = _duration(a.get("start_iso", ""), a.get("end_iso", ""))
    out = {"start_datetime": a.get("start_iso"), "event_duration_hour": hours, "event_duration_minutes": minutes,
           "summary": a.get("title", ""), "attendees": a.get("attendees", [])}
    if a.get("description"):
        out["description"] = a["description"]
    return out


def _move_args(a: dict) -> dict:
    hours, minutes = _duration(a.get("start_iso", ""), a.get("end_iso", ""))
    return {"calendar_id": "primary", "event_id": a.get("event_id"), "start_datetime": a.get("start_iso"),
            "event_duration_hour": hours, "event_duration_minutes": minutes}


def _short(text: str, n: int = 140) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


READ = [
    Action("email.list_recent", "gmail", "GMAIL_FETCH_EMAILS", "read", "List recent emails.",
           _obj({"hours_back": I, "query": S}, []),
           lambda a: {"query": f"after:{_after_epoch(int(a.get('hours_back', 24)))} {a.get('query') or ''}".strip(),
                      "max_results": int(a.get("max_results", 25)), "include_payload": True}),
    Action("email.get_thread", "gmail", "GMAIL_FETCH_MESSAGE_BY_THREAD_ID", "read", "Fetch an email thread.",
           _obj({"thread_id": S}, ["thread_id"]), lambda a: {"thread_id": a["thread_id"]}),
    Action("email.list_sent", "gmail", "GMAIL_FETCH_EMAILS", "read", "List sent emails.",
           _obj({"max_results": I}, []),
           lambda a: {"query": "in:sent", "max_results": int(a.get("max_results", 100)), "include_payload": True}),
    Action("email.get_attachment", "gmail", "GMAIL_GET_ATTACHMENT", "read", "Download an attachment.",
           _obj({"message_id": S, "attachment_id": S, "filename": S}, ["message_id", "attachment_id", "filename"]),
           lambda a: {"message_id": a["message_id"], "attachment_id": a["attachment_id"], "file_name": a["filename"]}),
    Action("calendar.list_events", "googlecalendar", "GOOGLECALENDAR_EVENTS_LIST", "read", "List upcoming events.",
           _obj({"hours_ahead": I, "hours_back": I}, []),
           lambda a: {"calendarId": "primary", "timeMin": _iso_now_plus(-int(a.get("hours_back", 0))),
                      "timeMax": _iso_now_plus(int(a.get("hours_ahead", 72))), "singleEvents": True,
                      "orderBy": "startTime", "maxResults": 50}),
    Action("slack.list_mentions", "slack", "SLACK_SEARCH_MESSAGES", "read", "Search Slack messages.",
           _obj({"query": S, "count": I}, []),
           lambda a: {"query": a.get("query") or "to:me", "count": int(a.get("count", 20)), "sort": "timestamp"}),
    Action("github.list_issues", "github", "GITHUB_LIST_REPOSITORY_ISSUES", "read", "List repository issues.",
           _obj({"repo": S, "since_hours": I}, ["repo"]),
           lambda a: {"owner": _split_repo(a["repo"])[0], "repo": _split_repo(a["repo"])[1], "state": "open",
                      "since": _iso_now_plus(-int(a.get("since_hours", 72))), "per_page": 30}),
    Action("github.get_file", "github", "GITHUB_GET_REPOSITORY_CONTENT", "read", "Read a file from a repository.",
           _obj({"repo": S, "path": S}, ["repo", "path"]),
           lambda a: {"owner": _split_repo(a["repo"])[0], "repo": _split_repo(a["repo"])[1], "path": a["path"]}),
    Action("linear.list_teams", "linear", "LINEAR_LIST_LINEAR_TEAMS", "read", "List Linear teams.",
           _obj({}, []), lambda a: {}),
]

WRITE = [
    Action("email.draft", "gmail", "GMAIL_CREATE_EMAIL_DRAFT", "write", "Save an email as a Gmail draft.",
           _obj({"to": LIST_S, "subject": S, "body": S, "thread_id": S}, ["to", "subject", "body"]), _email_args,
           lambda a: f"Save Gmail draft to {', '.join(a.get('to') or [])}: “{_short(a.get('subject', ''), 80)}”"),
    Action("email.send", "gmail", "GMAIL_SEND_EMAIL", "write", "Send an email.",
           _obj({"to": LIST_S, "subject": S, "body": S, "thread_id": S}, ["to", "subject", "body"]), _email_args,
           lambda a: f"Send email to {', '.join(a.get('to') or [])}: “{_short(a.get('subject', ''), 80)}”"),
    Action("calendar.create_event", "googlecalendar", "GOOGLECALENDAR_CREATE_EVENT", "write", "Create a calendar event.",
           _obj({"title": S, "start_iso": S, "end_iso": S, "attendees": LIST_S, "description": S},
                ["title", "start_iso", "end_iso"]), _event_args,
           lambda a: f"Create event “{_short(a.get('title', ''), 80)}” {a.get('start_iso', '')} → {a.get('end_iso', '')}"),
    Action("calendar.move_event", "googlecalendar", "GOOGLECALENDAR_UPDATE_EVENT", "write", "Move a calendar event.",
           _obj({"event_id": S, "start_iso": S, "end_iso": S}, ["event_id", "start_iso", "end_iso"]), _move_args,
           lambda a: f"Move event {a.get('event_id', '')} to {a.get('start_iso', '')} → {a.get('end_iso', '')}"),
    Action("slack.post_message", "slack", "SLACK_SEND_MESSAGE", "write", "Post a Slack message.",
           _obj({"channel": S, "text": S}, ["channel", "text"]),
           lambda a: {"channel": a["channel"], "text": a["text"]},
           lambda a: f"Post in #{str(a.get('channel', '')).lstrip('#')}: {_short(a.get('text', ''))}"),
    Action("github.create_issue", "github", "GITHUB_CREATE_AN_ISSUE", "write", "Open a GitHub issue.",
           _obj({"repo": S, "title": S, "body": S}, ["repo", "title"]),
           lambda a: {"owner": _split_repo(a["repo"])[0], "repo": _split_repo(a["repo"])[1], "title": a["title"],
                      "body": a.get("body", "")},
           lambda a: f"Open GitHub issue in {a.get('repo', '')}: “{_short(a.get('title', ''), 100)}”"),
    Action("linear.create_issue", "linear", "LINEAR_CREATE_LINEAR_ISSUE", "write", "Create a Linear issue.",
           _obj({"team_id": S, "title": S, "description": S}, ["team_id", "title"]),
           lambda a: {"team_id": a["team_id"], "title": a["title"], "description": a.get("description", "")},
           lambda a: f"Create Linear issue in team {a.get('team_id', '')}: “{_short(a.get('title', ''), 100)}”"),
]

READ_ACTIONS: dict[str, Action] = {a.name: a for a in READ}
WRITE_ACTIONS: dict[str, Action] = {a.name: a for a in WRITE}
EMAIL_ACTIONS = ("email.draft", "email.send")
TEXT_FIELD = {"email.draft": "body", "email.send": "body", "slack.post_message": "text"}


def write_slugs() -> list[str]:
    return [a.slug for a in WRITE]


def all_slugs() -> list[str]:
    return sorted({a.slug for a in READ + WRITE})


_TYPES = {"string": str, "integer": int, "array": list, "object": dict}


def validate(action_name: str, args: dict | None) -> list[str]:
    action = WRITE_ACTIONS.get(action_name)
    if action is None:
        known = ", ".join(WRITE_ACTIONS)
        return [f"unknown or non-write action '{action_name}' (allowed: {known})"]
    if not isinstance(args, dict):
        return ["arguments must be an object"]
    errors = []
    props = action.params.get("properties", {})
    for key in action.params.get("required", []):
        if args.get(key) in (None, "", []):
            errors.append(f"missing required field '{key}'")
    for key, value in args.items():
        expected = _TYPES.get(props.get(key, {}).get("type", ""))
        if expected and value is not None and not isinstance(value, expected):
            errors.append(f"field '{key}' should be {props[key]['type']}")
        elif isinstance(value, list) and props.get(key, {}).get("items", {}).get("type") == "string" \
                and not all(isinstance(v, str) for v in value):
            errors.append(f"field '{key}' should be a list of strings")
    return errors


def preview(action_name: str, args: dict) -> str:
    action = WRITE_ACTIONS[action_name]
    return action.preview(args) if action.preview else action.description
