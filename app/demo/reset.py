"""Restore the seeded demo scenario (nightly in judge mode, or by the owner)."""
from __future__ import annotations

from app.db import get_conn
from app.demo.scenario import SEED_PROPOSALS, WATCH_TARGETS
from app.proposals import store
from app.watchlist import store as watchlist


def reset_demo() -> dict:
    with get_conn() as conn:
        seed_ids = [r["id"] for r in conn.execute("SELECT id FROM proposals WHERE seed = 1")]
        if seed_ids:
            marks = ",".join("?" * len(seed_ids))
            conn.execute(f"DELETE FROM feedback_events WHERE proposal_id IN ({marks})", seed_ids)
            conn.execute(f"DELETE FROM proposals WHERE id IN ({marks})", seed_ids)
        conn.execute("DELETE FROM feedback_events WHERE actor = 'judge'")
    for p in SEED_PROPOSALS:
        store.create(source=p["source"], kind=p["kind"], title=p["title"], why=p["why"], citations=p["citations"],
                     action=p.get("action"), arguments=p.get("arguments"), draft_text=p.get("draft_text"),
                     context_text=p.get("context_text"), seed=True)
    existing = {t["name"].lower(): t for t in watchlist.list_targets()}
    for t in WATCH_TARGETS:
        current = existing.get(t["name"].lower())
        if current is None:
            watchlist.add(t["name"], t["kind"], origin="manual", status="active")
        elif current["status"] != "active":
            watchlist.set_status(current["id"], "active")
    return {"seed_proposals": len(SEED_PROPOSALS), "watch_targets": len(WATCH_TARGETS)}
