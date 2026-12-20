"""Composio gateway — the only code that talks to Composio.

One Composio tool-router session per founder (user_id), reused across
restarts via its stored session id. Every call returns an ExecResult and
never raises, so sweeps and the executor can report failures cleanly."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

from app.config import settings
from app.db import kv_get, kv_set

logger = logging.getLogger("composio")
TOOLKITS = ("gmail", "googlecalendar", "slack", "github", "linear")


@dataclass
class ExecResult:
    ok: bool
    data: Any
    error: str | None = None


class AppGateway(Protocol):
    def execute(self, slug: str, arguments: dict) -> ExecResult: ...
    def connection_status(self) -> dict[str, str]: ...
    def authorize(self, toolkit: str, callback_url: str) -> str: ...


class ComposioGateway:
    def __init__(self, api_key: str, user_id: str):
        self.api_key, self.user_id = api_key, user_id
        self._session = None

    def _get_session(self):
        if self._session is None:
            from composio import Composio

            composio = Composio(api_key=self.api_key)
            key = f"composio_session_id:{self.user_id}"
            stored = kv_get(key)
            session = None
            if stored:
                try:
                    session = composio.use(stored)
                except Exception:
                    logger.info("stored Composio session %s unusable; creating a new one", stored)
            if session is None:
                session = composio.create(user_id=self.user_id, toolkits=list(TOOLKITS))
                kv_set(key, session.session_id)
            self._session = session
        return self._session

    def execute(self, slug: str, arguments: dict) -> ExecResult:
        try:
            res = self._get_session().execute(slug, arguments=arguments)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Composio %s failed: %s", slug, exc)
            return ExecResult(False, None, str(exc))
        result_type = getattr(res, "result_type", None)
        data, error = getattr(res, "data", None), getattr(res, "error", None)
        if result_type == "completed":
            return ExecResult(True, data, None)
        return ExecResult(False, data, str(error or f"tool returned {result_type}"))

    def connection_status(self) -> dict[str, str]:
        status = {t: "not_connected" for t in TOOLKITS}
        try:
            details = self._get_session().toolkits(toolkits=list(TOOLKITS))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Composio toolkit status failed: %s", exc)
            return {t: "unknown" for t in TOOLKITS}
        for item in getattr(details, "items", []) or []:
            conn = getattr(item, "connection", None)
            if getattr(item, "slug", None) in status:
                status[item.slug] = "active" if conn is not None and getattr(conn, "is_active", False) else "not_connected"
        return status

    def authorize(self, toolkit: str, callback_url: str) -> str:
        request = self._get_session().authorize(toolkit, callback_url=callback_url)
        return request.redirect_url


_apps: AppGateway | None = None


def get_apps() -> AppGateway:
    global _apps
    if _apps is None:
        if settings.fake_services:
            from app.demo.fakes import demo_apps

            _apps = demo_apps()
        else:
            _apps = ComposioGateway(settings.composio_api_key, settings.founder_user_id)
    return _apps


def set_apps(gateway: AppGateway | None) -> None:
    global _apps
    _apps = gateway


def run(action_name: str, args: dict) -> ExecResult:
    """Execute a catalogue action (read or write) by our action name."""
    from app.integrations.catalog import READ_ACTIONS, WRITE_ACTIONS

    action = READ_ACTIONS.get(action_name) or WRITE_ACTIONS[action_name]
    return get_apps().execute(action.slug, action.to_composio(args))
