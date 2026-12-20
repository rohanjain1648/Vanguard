"""Proposals: what Chief wants to do, waiting for the founder.

A proposal is validated against the write catalogue when created, carries an
exact human-readable preview of the change, and changes nothing until the
executor runs it after approval."""
from __future__ import annotations

import builtins

import json
from datetime import datetime, timezone
from typing import Callable

from app.db import get_conn
from app.integrations import catalog

# (context, rough_draft) -> (final_text, voice_version). Replaced by the voice
# module (app/voice/style.py) when it is imported; identity until then.
voice_hook: Callable[[str | None, str], tuple[str, str]] = lambda context, draft: (draft, "none")

_JSON_COLS = {"citations_json": "citations", "arguments_json": "arguments", "edited_arguments_json": "edited_arguments",
              "result_json": "result"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row(row, include_context: bool = True) -> dict:
    out = dict(row)
    for col, key in _JSON_COLS.items():
        raw = out.pop(col)
        out[key] = json.loads(raw) if raw else None
    out["citations"] = out["citations"] or []
    if not include_context:
        out.pop("context_text", None)
    return out


def clean_citations(citations) -> list[dict]:
    """Model-supplied citations: keep dicts with a text label; links only if http(s)."""
    out = []
    for c in citations if isinstance(citations, builtins.list) else []:
        if not isinstance(c, dict) or not isinstance(c.get("label") or c.get("url"), str):
            continue
        item = {"label": str(c.get("label") or c.get("url"))[:300]}
        url = c.get("url")
        if isinstance(url, str) and url.lower().startswith(("https://", "http://")):
            item["url"] = url[:2000]
        out.append(item)
    return out[:12]


def create(*, source: str, kind: str, title: str, why: str, citations: list[dict], action: str | None,
           arguments: dict | None, draft_text: str | None, context_text: str | None, seed: bool = False) -> int:
    if kind not in ("action", "brief"):
        raise ValueError("kind must be 'action' or 'brief'")
    preview, voice_version = None, None
    args = dict(arguments or {})
    if kind == "action":
        if not action:
            raise ValueError("an action proposal needs an action")
        field = catalog.TEXT_FIELD.get(action)
        if field:
            if draft_text and not seed:
                draft_text, voice_version = voice_hook(context_text, draft_text)
            if draft_text:
                args[field] = draft_text
            elif args.get(field):
                draft_text = args[field]
        errors = catalog.validate(action, args)
        if errors:
            raise ValueError("; ".join(errors))
        preview = catalog.preview(action, args)
    else:
        action, args = None, {}
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO proposals (created_at, source, kind, title, why, citations_json, toolkit_action,
               arguments_json, draft_text, preview_text, context_text, status, voice_version, seed)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
            (_now(), source, kind, title[:300], why[:2000], json.dumps(clean_citations(citations)), action,
             json.dumps(args) if action else None, draft_text, preview, context_text, voice_version, int(seed)),
        )
        return cur.lastrowid


def get(proposal_id: int) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
    return _row(row) if row else None


def list(status: str = "pending", limit: int = 50) -> list[dict]:  # noqa: A001 - module-level API name
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM proposals WHERE status = ? ORDER BY created_at DESC, id DESC LIMIT ?", (status, limit)
        ).fetchall()
    return [_row(r, include_context=False) for r in rows]


def counts() -> dict[str, int]:
    with get_conn() as conn:
        rows = conn.execute("SELECT status, COUNT(*) AS n FROM proposals GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}
