"""Inbox sweep: new emails (with attachments read by Nemotron VL), calendar
events, Slack mentions and GitHub issues -> the agent loop in triage mode.

Idempotent: the email checkpoint only advances after a fully clean pass, and
events / Slack messages / issues are remembered as seen once triaged."""
from __future__ import annotations

import logging
import math
import threading
from datetime import datetime, timedelta, timezone

from app.agent.loop import run_triage
from app.config import settings
from app.db import kv_get, kv_set
from app.integrations import composio_gw, normalize, vision
from app.skills.app_skills import attachment_bytes, truncate

logger = logging.getLogger("sweep.inbox")
SUPPORTED_ATTACHMENTS = vision.IMAGE_MIMES | {"application/pdf"}
_LOCK = threading.Lock()  # scheduled and manual sweeps must not overlap


def _read(action: str, args: dict):
    res = composio_gw.run(action, args)
    if not res.ok:
        raise RuntimeError(f"{action}: {res.error}")
    return res.data


def _seen(key: str) -> bool:
    return kv_get(f"seen:{key}") is not None


def _mark_seen(keys: list[str], now: datetime) -> None:
    for key in keys:
        kv_set(f"seen:{key}", now.isoformat())


def _attachment_notes(msg: dict) -> list[str]:
    notes, attempts = [], 0
    for att in msg["attachments"]:
        if attempts >= vision.MAX_ATTACHMENTS:
            break
        if att["mime"].lower() not in SUPPORTED_ATTACHMENTS or att["size"] > vision.MAX_BYTES:
            continue
        attempts += 1
        try:
            data = attachment_bytes(_read("email.get_attachment", {"message_id": msg["id"], "attachment_id": att["id"],
                                                                    "filename": att["filename"]}))
        except RuntimeError:
            logger.warning("attachment %s download failed", att["filename"])
            continue
        if data and len(data) <= vision.MAX_BYTES:
            note = vision.describe_attachment(data, att["mime"], att["filename"])
            if note:
                notes.append(f"{att['filename']}: {note}")
    return notes


def _email_items(hours_back: int) -> tuple[list[dict], list[str]]:
    msgs = normalize.emails(_read("email.list_recent", {"hours_back": hours_back, "query": "-in:sent -category:promotions"}))
    msgs = [m for m in msgs if m["id"] and not _seen(f"email:{m['id']}")]
    return [{
        "id": m["id"], "thread_id": m["thread_id"], "type": "email", "from": m["from"], "subject": m["subject"],
        "summary": m["subject"], "text": truncate(m["text"]), "attachment_notes": _attachment_notes(m),
        "attachments": [{"id": a["id"], "filename": a["filename"], "mime": a["mime"]} for a in m["attachments"]],
    } for m in msgs], [f"email:{m['id']}" for m in msgs]


def run_inbox_sweep(now: datetime | None = None) -> dict:
    if not _LOCK.acquire(blocking=False):
        logger.info("inbox sweep skipped: another sweep is running")
        return {"items": 0, "ok": True, "skipped": "already running"}
    try:
        return _sweep(now or datetime.now(timezone.utc))
    finally:
        _LOCK.release()


def _sweep(now: datetime) -> dict:
    apps = composio_gw.get_apps()
    status = apps.connection_status()
    if status.get("gmail") != "active":
        logger.info("inbox sweep skipped: Gmail not connected")
        return {"items": 0, "ok": True, "skipped": "gmail not connected"}

    last = kv_get("last_inbox_sweep")
    since = datetime.fromisoformat(last) if last else now - timedelta(hours=24)
    hours_back = max(1, math.ceil((now - since).total_seconds() / 3600))
    total, all_ok = 0, True

    batches: list[tuple[str, callable]] = [("inbox", lambda: _email_items(hours_back))]
    if status.get("googlecalendar") == "active":
        batches.append(("calendar", _event_items))
    if status.get("slack") == "active":
        batches.append(("slack", _slack_items))
    if status.get("github") == "active" and settings.github_watch_repos:
        batches.append(("github", _issue_items))

    for source, collect in batches:
        try:
            items, seen_keys = collect()
            if items:
                summary = run_triage(items, source=source)
                logger.info("triage %s (%d items): %s", source, len(items), summary[:200])
                total += len(items)
            _mark_seen(seen_keys, now)
        except Exception:  # noqa: BLE001 - one source failing must not stop the others
            logger.exception("inbox sweep failed for %s; will retry next tick", source)
            all_ok = False

    if all_ok:
        kv_set("last_inbox_sweep", now.isoformat())
    return {"items": total, "ok": all_ok, "skipped": None}


def _event_items() -> tuple[list[dict], list[str]]:
    events = normalize.events(_read("calendar.list_events", {"hours_ahead": 72}))
    fresh = [e for e in events if not _seen(f"event:{e['id']}:{e['start_iso']}")]
    items = [{"id": e["id"], "type": "event", "summary": e["title"], "start": e["start_iso"], "end": e["end_iso"],
              "attendees": e["attendees"], "text": truncate(e["description"], 2000)} for e in fresh]
    return items, [f"event:{e['id']}:{e['start_iso']}" for e in fresh]


def _slack_items() -> tuple[list[dict], list[str]]:
    msgs = normalize.slack_messages(_read("slack.list_mentions", {}))
    fresh = [m for m in msgs if m["id"] and not _seen(f"slack:{m['id']}")]
    items = [{"id": m["id"], "type": "slack", "summary": truncate(m["text"], 120), "channel": m["channel"],
              "user": m["user"], "text": truncate(m["text"]), "permalink": m["permalink"]} for m in fresh]
    return items, [f"slack:{m['id']}" for m in fresh]


def _issue_items() -> tuple[list[dict], list[str]]:
    items, keys = [], []
    for repo in settings.github_watch_repos:
        for issue in normalize.issues(_read("github.list_issues", {"repo": repo, "since_hours": 72})):
            key = f"issue:{repo}#{issue['id']}"
            if _seen(key):
                continue
            items.append({"id": issue["id"], "type": "github_issue", "repo": repo, "summary": issue["title"],
                          "text": truncate(issue["body"]), "url": issue["url"]})
            keys.append(key)
    return items, keys
