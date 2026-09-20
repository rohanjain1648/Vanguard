"""The "always-on" part. Runs the agent loop in triage mode on a timer,
independent of whether anyone has the dashboard open. Idempotent via a
`last_run` checkpoint: a missed or double tick doesn't reprocess or
duplicate flagged items on a clean run; a failed run is retried next tick
rather than silently losing items (see `triage_job`)."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.agent.loop import run_triage
from app.auth.google_oauth import has_credentials
from app.config import settings
from app.connectors.calendar import CalendarConnector
from app.connectors.gmail import GmailConnector
from app.db import get_conn

logger = logging.getLogger("scheduler")

_gmail = GmailConnector()
_calendar = CalendarConnector()
_scheduler = AsyncIOScheduler()


def _get_last_run() -> datetime:
    with get_conn() as conn:
        row = conn.execute("SELECT last_run FROM scheduler_state WHERE id = 1").fetchone()
    if row and row["last_run"]:
        return datetime.fromisoformat(row["last_run"])
    return datetime.now(timezone.utc) - timedelta(hours=24)  # first run: seed with last day


def _set_last_run(ts: datetime) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO scheduler_state (id, last_run) VALUES (1, ?)
            ON CONFLICT(id) DO UPDATE SET last_run = excluded.last_run
            """,
            (ts.isoformat(),),
        )


def triage_job() -> None:
    if not has_credentials():
        logger.info("Skipping triage cycle: Google account not connected yet.")
        return

    since = _get_last_run()
    now = datetime.now(timezone.utc)
    all_ok = True

    for connector in (_gmail, _calendar):
        name = type(connector).__name__
        try:
            new_items = connector.list_new_since(since)
            if new_items:
                summary = run_triage(new_items)
                logger.info("Triage pass (%s, %d items): %s", name, len(new_items), summary)
        except Exception:
            logger.exception("Triage cycle failed for %s — will retry next tick", name)
            all_ok = False

    # Only advance the checkpoint on a clean pass, so a failure gets retried
    # (possible duplicate flags on retry) rather than silently skipped.
    if all_ok:
        _set_last_run(now)


def start_scheduler() -> None:
    _scheduler.add_job(
        triage_job,
        "interval",
        minutes=settings.triage_interval_minutes,
        id="triage",
        replace_existing=True,
    )
    _scheduler.start()


def stop_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
