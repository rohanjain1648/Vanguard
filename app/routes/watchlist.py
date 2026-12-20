from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth.session import any_role, owner_only
from app.watchlist import store, suggest

router = APIRouter(prefix="/api/watchlist")


class TargetBody(BaseModel):
    name: str
    kind: Literal["customer", "prospect", "competitor", "vendor", "investor", "topic"]
    query: str | None = None
    domains: list[str] | None = None


class StatusBody(BaseModel):
    status: Literal["suggested", "active", "muted"]


@router.get("")
def get_watchlist(role: str = Depends(any_role)):
    return {"targets": store.list_targets(), "signals": store.recent_signals(limit=40)}


@router.post("")
def add_target(body: TargetBody, role: str = Depends(any_role)):
    return {"id": store.add(body.name, body.kind, query=body.query, domains=body.domains)}


@router.post("/{target_id}/status")
def set_status(target_id: int, body: StatusBody, role: str = Depends(any_role)):
    store.set_status(target_id, body.status)
    return {"status": body.status}


@router.post("/suggest")
def suggest_targets(role: str = Depends(owner_only)):
    return {"created": suggest.apply_suggestions()}
