"""The executor — the ONLY code path that changes a connected app.

It runs a proposal's write action through Composio after the founder (or a
judge, in demo mode) approves it. Approval is claimed atomically, so a double
click or a second tab can never run the same write twice."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Callable

from app.config import settings
from app.db import get_conn
from app.integrations import catalog, composio_gw
from app.proposals import store


logger = logging.getLogger("executor")


class Conflict(Exception):
    """The proposal is not in a state that allows this transition."""


# (context, final_text) -> None. Replaced by the voice module; no-op until then.
feedback_hook: Callable[[str, str], None] = lambda context, text: None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _claim(proposal_id: int, from_status: str) -> None:
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE proposals SET status = 'approved' WHERE id = ? AND status = ?", (proposal_id, from_status)
        )
    if cur.rowcount != 1:
        raise Conflict(f"proposal {proposal_id} is not {from_status}")


def _feedback(proposal_id: int, decision: str, actor: str, reason: str | None = None) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO feedback_events (proposal_id, decision, reason, actor, created_at) VALUES (?, ?, ?, ?, ?)",
            (proposal_id, decision, reason, actor, _now()),
        )


def _finish(proposal_id: int, status: str, result: dict, edited_args: dict | None, edited_draft: str | None) -> dict:
    with get_conn() as conn:
        conn.execute(
            "UPDATE proposals SET status = ?, result_json = ?, edited_arguments_json = COALESCE(?, edited_arguments_json),"
            " edited_draft_text = COALESCE(?, edited_draft_text) WHERE id = ?",
            (status, json.dumps(result, default=str), json.dumps(edited_args) if edited_args else None, edited_draft,
             proposal_id),
        )
    return store.get(proposal_id)


def _judge_edited(proposal_id: int) -> bool:
    with get_conn() as conn:
        row = conn.execute("SELECT 1 FROM feedback_events WHERE proposal_id = ? AND decision = 'edit' AND actor = 'judge'",
                           (proposal_id,)).fetchone()
    return row is not None


def _limit_to_allowlist(values, label: str) -> tuple[list, str | None]:
    values = values if isinstance(values, list) else []
    keep = [v for v in values if isinstance(v, str) and v.lower() in settings.send_allowlist]
    dropped = [str(v) for v in values if v not in keep]
    if not dropped:
        return keep, None
    return keep, f"Demo mode: {', '.join(dropped)} is not on the send allowlist, so {label}."


def _run(p: dict, *, actor: str, mode: str | None, edited_arguments: dict | None, edited_draft: str | None) -> dict:
    try:
        return _execute(p, actor=actor, mode=mode, edited_arguments=edited_arguments, edited_draft=edited_draft)
    except Exception as exc:  # noqa: BLE001 - a proposal must never be left stuck in 'approved'
        logger.exception("executing proposal %s failed", p["id"])
        return _finish(p["id"], "failed", {"ok": False, "action": p["toolkit_action"], "error": f"unexpected error: {exc}",
                                           "notice": None}, None, None)


def _execute(p: dict, *, actor: str, mode: str | None, edited_arguments: dict | None, edited_draft: str | None) -> dict:
    action = p["toolkit_action"]
    if action in catalog.EMAIL_ACTIONS and mode in ("draft", "send"):
        action = "email.send" if mode == "send" else "email.draft"
    args = dict(edited_arguments if edited_arguments is not None else (p["edited_arguments"] or p["arguments"] or {}))
    final_text = edited_draft if edited_draft is not None else (p["edited_draft_text"] or p["draft_text"])
    field = catalog.TEXT_FIELD.get(action)
    if field and final_text:
        args[field] = final_text
    notice = None
    errors = catalog.validate(action, args)
    if not errors and actor == "judge":
        if action == "email.send":
            _, notice = _limit_to_allowlist(args.get("to"), "this was saved as a draft")
            if notice:
                action = "email.draft"
        elif action == "calendar.create_event" and args.get("attendees"):
            args["attendees"], notice = _limit_to_allowlist(args["attendees"], "they were left off the invite")
    if errors:
        result = {"ok": False, "action": action, "error": "; ".join(errors), "notice": notice}
    else:
        res = composio_gw.run(action, args)
        result = {"ok": res.ok, "action": action, "error": res.error, "notice": notice,
                  "data": json.dumps(res.data, default=str)[:2000] if res.data is not None else None}
    status = "executed" if result["ok"] else "failed"
    out = _finish(p["id"], status, result, edited_arguments, edited_draft)
    if (result["ok"] and actor == "owner" and final_text and p.get("context_text") and not p.get("seed")
            and not _judge_edited(p["id"])):
        feedback_hook(p["context_text"], final_text)
    return out


def approve(proposal_id: int, *, actor: str, mode: str | None = None, edited_arguments: dict | None = None,
            edited_draft: str | None = None) -> dict:
    p = store.get(proposal_id)
    if p is None:
        raise KeyError(proposal_id)
    _claim(proposal_id, "pending")
    edited = (edited_arguments is not None and edited_arguments != p["arguments"]) or (
        edited_draft is not None and edited_draft != p["draft_text"])
    _feedback(proposal_id, "edit" if edited else "approve", actor)
    if p["kind"] == "brief":
        return _finish(proposal_id, "executed", {"ok": True, "acknowledged": True}, None, None)
    return _run(p, actor=actor, mode=mode, edited_arguments=edited_arguments, edited_draft=edited_draft)


def retry(proposal_id: int, *, actor: str) -> dict:
    p = store.get(proposal_id)
    if p is None:
        raise KeyError(proposal_id)
    _claim(proposal_id, "failed")
    mode = None
    if p["result"] and p["result"].get("action") in catalog.EMAIL_ACTIONS:
        mode = "send" if p["result"]["action"] == "email.send" else "draft"
    return _run(p, actor=actor, mode=mode, edited_arguments=None, edited_draft=None)


def dismiss(proposal_id: int, *, actor: str, reason: str | None = None) -> None:
    with get_conn() as conn:
        cur = conn.execute("UPDATE proposals SET status = 'dismissed' WHERE id = ? AND status IN ('pending', 'failed')",
                           (proposal_id,))
    if cur.rowcount != 1:
        raise Conflict(f"proposal {proposal_id} cannot be dismissed")
    _feedback(proposal_id, "dismiss", actor, (reason or "")[:500] or None)
