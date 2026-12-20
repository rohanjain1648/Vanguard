from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse

from app.auth.session import any_role, owner_only
from app.config import settings
from app.integrations import composio_gw
from app.integrations.composio_gw import TOOLKITS

router = APIRouter()


@router.get("/api/connections")
def connections(role: str = Depends(any_role)):
    return {"status": composio_gw.get_apps().connection_status(), "missing_settings": settings.missing()}


@router.get("/connections/{toolkit}/connect")
def connect(toolkit: str, role: str = Depends(owner_only)):
    if toolkit not in TOOLKITS:
        raise HTTPException(404, "unknown toolkit")
    url = composio_gw.get_apps().authorize(toolkit, f"{settings.app_base_url.rstrip('/')}/connections/callback")
    return RedirectResponse(url, status_code=303)


@router.get("/connections/callback")
def callback():
    return RedirectResponse("/#connections", status_code=303)
