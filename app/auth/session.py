"""Two roles, two passwords: `owner` (the founder) and `judge` (hosted demo).
Judges can try everything except owner-only actions, and their clicks never
train the founder's voice model."""
from __future__ import annotations

import hmac

from fastapi import HTTPException, Request

from app.config import settings


def login_role(password: str) -> str | None:
    given = (password or "").encode("utf-8")
    if settings.owner_password and hmac.compare_digest(given, settings.owner_password.encode("utf-8")):
        return "owner"
    if settings.judge_password and hmac.compare_digest(given, settings.judge_password.encode("utf-8")):
        return "judge"
    return None


def current_role(request: Request) -> str | None:
    role = request.session.get("role")
    return role if role in ("owner", "judge") else None


def require_role(*roles: str):
    allowed = roles or ("owner", "judge")

    def dependency(request: Request) -> str:
        role = current_role(request)
        if role is None:
            raise HTTPException(status_code=401, detail="login required")
        if role not in allowed:
            raise HTTPException(status_code=403, detail="not allowed in demo mode")
        return role

    return dependency


any_role = require_role("owner", "judge")
owner_only = require_role("owner")
