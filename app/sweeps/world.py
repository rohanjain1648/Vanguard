"""World watcher: Tavily news about each watch target, linked to the founder's
own commitments by Nemotron, filtered hard for precision.

Per sweep: search each active target (news, last day) -> dedupe by normalized
URL across targets and sweeps -> extract the best new pages -> build the
commitments context (upcoming meetings, recent threads, open issues that
mention the target) -> structured relevance judgement -> proposal only when
relevant and score >= WORLD_RELEVANCE_THRESHOLD."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

from app.agent.client import structured
from app.agent.prompts import JUDGE_SYSTEM
from app.config import settings
from app.db import get_conn
from app.integrations import catalog, composio_gw, normalize, tavily_gw
from app.proposals import store
from app.watchlist import store as watchlist

logger = logging.getLogger("sweep.world")
JUDGED_PER_TARGET = 2

JUDGEMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "relevant": {"type": "boolean"},
        "score": {"type": "number"},
        "linked_commitment": {"type": "string"},
        "why": {"type": "string"},
        "suggested_action": {"type": "string"},
        "action": {"type": ["string", "null"]},
        "arguments": {"type": ["object", "null"]},
        "draft_text": {"type": ["string", "null"]},
    },
    "required": ["relevant", "score", "linked_commitment", "why", "suggested_action", "action", "arguments", "draft_text"],
}


def normalize_url(url: str) -> str:
    parts = urlsplit((url or "").strip())
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower() or "https", parts.netloc.lower().removeprefix("www."), path, "", ""))


def url_hash(url: str) -> str:
    return hashlib.sha256(normalize_url(url).encode()).hexdigest()


def _insert_signal(target_id: int, r: dict, now: datetime) -> int | None:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO world_signals (target_id, url_hash, url, title, snippet, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (target_id, url_hash(r["url"]), r["url"], r.get("title") or r["url"], (r.get("content") or "")[:1000],
             now.isoformat()),
        )
        return cur.lastrowid if cur.rowcount == 1 else None


def _mentions(text: str, target: dict) -> bool:
    text = (text or "").lower()
    needles = [target["name"].lower()] + [d.lower() for d in target["domains"]]
    return any(n and n in text for n in needles)


def _read(action: str, args: dict):
    res = composio_gw.run(action, args)
    return res.data if res.ok else None


def build_commitments(target: dict) -> dict:
    events = [e for e in normalize.events(_read("calendar.list_events", {"hours_ahead": 24 * 7}) or {})
              if _mentions(" ".join([e["title"], e["description"], " ".join(e["attendees"])]), target)]
    threads = normalize.emails(_read("email.list_recent", {"hours_back": 24 * 14, "query": f'"{target["name"]}"'}) or {})
    issues = []
    for repo in settings.github_watch_repos:
        issues += [dict(i, repo=repo) for i in normalize.issues(_read("github.list_issues", {"repo": repo, "since_hours": 24 * 30}) or {})
                   if _mentions(i["title"] + " " + i["body"], target)]
    return {
        "events": [{"id": e["id"], "title": e["title"], "start": e["start_iso"], "attendees": e["attendees"]} for e in events[:5]],
        "threads": [{"thread_id": t["thread_id"], "from": t["from"], "subject": t["subject"], "text": t["text"][:500]}
                    for t in threads[:5]],
        "issues": [{"repo": i["repo"], "id": i["id"], "title": i["title"], "url": i["url"]} for i in issues[:5]],
    }


def judge(signal: dict, target: dict, commitments: dict) -> dict:
    system = JUDGE_SYSTEM.replace("{actions}", ", ".join(catalog.WRITE_ACTIONS))
    payload = {
        "watch_target": {"name": target["name"], "kind": target["kind"]},
        "web_result": {"title": signal["title"], "url": signal["url"], "snippet": signal.get("snippet", ""),
                       "page_text": (signal.get("extracted_text") or "")[:4000]},
        "commitments": commitments,
    }
    return structured([{"role": "system", "content": system},
                       {"role": "user", "content": json.dumps(payload, indent=1)}], "signal_judgement", JUDGEMENT_SCHEMA)


def _citations(signal: dict, commitments: dict) -> list[dict]:
    cites = [{"label": signal["title"], "url": signal["url"]}]
    cites += [{"label": f"Calendar: {e['title']} ({e['start']})"} for e in commitments["events"]]
    cites += [{"label": f"Email: {t['subject']} — {t['from']}"} for t in commitments["threads"][:2]]
    cites += [{"label": f"Issue: {i['repo']}#{i['id']} {i['title']}", "url": i["url"]} for i in commitments["issues"][:2]]
    return cites


def _propose(signal: dict, target: dict, j: dict, commitments: dict) -> int:
    title = f"{target['name']}: {signal['title']}"[:160]
    why = f"{j.get('why', '').strip()}\nLinked to: {j.get('linked_commitment', '').strip()}".strip()
    cites = _citations(signal, commitments)
    context = commitments["threads"][0]["text"] if commitments["threads"] else None
    if j.get("action"):
        try:
            return store.create(source="world", kind="action", title=title, why=why, citations=cites, action=j["action"],
                                arguments=j.get("arguments") or {}, draft_text=j.get("draft_text"), context_text=context)
        except ValueError as exc:
            logger.info("judge action rejected (%s); falling back to brief", exc)
    return store.create(source="world", kind="brief", title=title,
                        why=f"{why}\nSuggested: {j.get('suggested_action', '').strip()}", citations=cites,
                        action=None, arguments=None, draft_text=None, context_text=None)


def run_world_sweep(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    web = tavily_gw.get_web()
    out = {"signals_new": 0, "proposals": 0, "budget_exhausted": False, "targets": 0}
    for target in watchlist.list_targets("active"):
        if web.budget_left() <= 0:
            out["budget_exhausted"] = True
            break
        out["targets"] += 1
        results = web.search(target["query"], topic="news", time_range="day", max_results=5,
                             include_domains=None)
        new = []
        for r in results:
            sid = _insert_signal(target["id"], r, now)
            if sid:
                new.append({"id": sid, "url": r["url"], "title": r.get("title") or r["url"],
                            "snippet": (r.get("content") or "")[:1000], "score": r.get("score", 0)})
        out["signals_new"] += len(new)
        if not new:
            continue
        top = sorted(new, key=lambda s: s["score"], reverse=True)[:JUDGED_PER_TARGET]
        pages = web.extract([s["url"] for s in top])
        commitments = build_commitments(target)
        for signal in top:
            signal["extracted_text"] = pages.get(signal["url"], "")
            try:
                j = judge(signal, target, commitments)
            except Exception:  # noqa: BLE001
                logger.exception("judging failed for %s", signal["url"])
                continue
            proposal_id = None
            try:
                score = float(j.get("score") or 0)
            except (TypeError, ValueError):
                score = 0.0
            if j.get("relevant") is True and score >= settings.world_relevance_threshold:
                proposal_id = _propose(signal, target, j, commitments)
                out["proposals"] += 1
            with get_conn() as conn:
                conn.execute("UPDATE world_signals SET extracted_text = ?, judged_json = ?, proposal_id = ? WHERE id = ?",
                             (signal["extracted_text"][:20000], json.dumps(j), proposal_id, signal["id"]))
    return out
