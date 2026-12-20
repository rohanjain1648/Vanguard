"""Pre-meeting briefs: for meetings in the next 12 hours with someone outside
the founder's company, a short cited brief on what changed at that company."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from app import identity
from app.agent.client import get_llm
from app.agent.prompts import BRIEF_SYSTEM
from app.db import kv_get, kv_set
from app.integrations import composio_gw, normalize, tavily_gw
from app.proposals import store

logger = logging.getLogger("sweep.briefings")
LOOKAHEAD_HOURS = 12
MAX_COMPANIES = 2


def run_briefings(now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    res = composio_gw.run("calendar.list_events", {"hours_ahead": LOOKAHEAD_HOURS})
    if not res.ok:
        return 0
    web, made = tavily_gw.get_web(), 0
    for ev in normalize.events(res.data):
        flag = f"brief:{ev['id']}"
        if kv_get(flag):
            continue
        domains = []
        for a in ev["attendees"]:
            d = identity.domain_of(a)
            if identity.is_external(a) and d not in domains:
                domains.append(d)
        if not domains:
            continue
        results = []
        for domain in domains[:MAX_COMPANIES]:
            results += [dict(r, company=identity.company_name(domain))
                        for r in web.search(identity.company_name(domain), topic="news", time_range="week", max_results=5)]
        payload = {"meeting": {"title": ev["title"], "start": ev["start_iso"], "attendees": ev["attendees"]},
                   "news": [{"company": r["company"], "title": r["title"], "url": r["url"], "snippet": r["content"][:400]}
                            for r in results]}
        try:
            body = get_llm().chat([{"role": "system", "content": BRIEF_SYSTEM},
                                   {"role": "user", "content": json.dumps(payload, indent=1)}]).content or ""
        except Exception:  # noqa: BLE001
            logger.exception("brief generation failed for %s", ev["title"])
            continue
        store.create(source="calendar", kind="brief", title=f"Brief: {ev['title']}", why=body.strip() or "No notable news.",
                     citations=[{"label": r["title"], "url": r["url"]} for r in results[:6]], action=None, arguments=None,
                     draft_text=None, context_text=None)
        kv_set(flag, now.isoformat())
        made += 1
    return made
