from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Request

from app import usage
from app.auth.session import any_role, current_role, owner_only
from app.config import settings

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/api/me")
def me(request: Request, role: str = Depends(any_role)):
    return {"role": role, "judge_mode": role == "judge", "missing_settings": settings.missing(),
            "fake_services": settings.fake_services, "reasoner_model": settings.reasoner_model}


@router.get("/api/usage")
def get_usage(role: str = Depends(any_role)):
    return usage.summary()


def _run_sweep(name: str):
    if name == "inbox":
        from app.sweeps.inbox import run_inbox_sweep
        return run_inbox_sweep()
    if name == "world":
        from app.sweeps.world import run_world_sweep
        return run_world_sweep()
    from app.sweeps.briefings import run_briefings
    return run_briefings()


@router.post("/api/sweeps/{name}/run", status_code=202)
def run_sweep(name: Literal["inbox", "world", "briefings"], tasks: BackgroundTasks, role: str = Depends(owner_only)):
    tasks.add_task(_run_sweep, name)
    return {"status": "started", "sweep": name}


@router.post("/api/demo/reset")
def demo_reset(role: str = Depends(owner_only)):
    from app.demo.reset import reset_demo

    return reset_demo()
