"""The always-on part: sweeps and voice upkeep on timers, independent of the UI."""
from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler

from app.config import settings

logger = logging.getLogger("scheduler")
_scheduler: BackgroundScheduler | None = None


def _safe(name: str, fn):
    def job():
        try:
            result = fn()
            logger.info("%s finished: %s", name, result)
        except Exception:  # noqa: BLE001
            logger.exception("%s failed", name)
    return job


def _voice_upkeep():
    from app.voice import finetune, style

    polled = finetune.poll_jobs() if finetune.list_models() else 0
    refreshed = style.maybe_refresh_style_card(settings.voice_dataset)
    return {"polled": polled, "style_card_refreshed": refreshed}


def start() -> None:
    global _scheduler
    if not settings.enable_scheduler or _scheduler is not None:
        return
    from app.demo.reset import reset_demo
    from app.sweeps.briefings import run_briefings
    from app.sweeps.inbox import run_inbox_sweep
    from app.sweeps.world import run_world_sweep

    s = BackgroundScheduler(timezone="UTC", job_defaults={"coalesce": True, "max_instances": 1})
    s.add_job(_safe("inbox", run_inbox_sweep), "interval", minutes=settings.triage_interval_minutes, id="inbox")
    s.add_job(_safe("world", run_world_sweep), "interval", hours=settings.world_sweep_hours, id="world")
    s.add_job(_safe("briefings", run_briefings), "interval", minutes=30, id="briefings")
    s.add_job(_safe("voice", _voice_upkeep), "interval", minutes=10, id="voice")
    if settings.judge_password:
        s.add_job(_safe("demo_reset", reset_demo), "cron", hour=3, minute=0, id="demo_reset")
    s.start()
    _scheduler = s


def stop() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
