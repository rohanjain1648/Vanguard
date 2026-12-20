"""Tavily gateway — the only code that talks to Tavily.

Every call is metered into the usage ledger and stops at the daily credit cap
(TAVILY_DAILY_CREDIT_CAP), so the always-on watcher cannot drain credits.
Errors (429/432/433, network) return empty results and are logged."""
from __future__ import annotations

import logging
import math
import time
from typing import Any, Protocol

from app import usage
from app.config import settings

logger = logging.getLogger("tavily")


class WebGateway(Protocol):
    def search(self, query: str, *, topic: str = "news", time_range: str = "day", max_results: int = 5,
               include_domains: list[str] | None = None) -> list[dict]: ...
    def extract(self, urls: list[str]) -> dict[str, str]: ...
    def research(self, query: str, timeout_s: int = 120) -> dict | None: ...
    def budget_left(self) -> int: ...


class TavilyGateway:
    def __init__(self, api_key: str, client: Any = None):
        if client is None:
            from tavily import TavilyClient

            client = TavilyClient(api_key)
        self._client = client

    def credits_used_today(self) -> int:
        return usage.tavily_credits_today()

    def budget_left(self) -> int:
        return max(settings.tavily_daily_credit_cap - self.credits_used_today(), 0)

    def _guard(self, kind: str, cost: int) -> bool:
        if self.budget_left() < cost:
            logger.info("Tavily %s skipped: daily credit budget reached", kind)
            return False
        return True

    def search(self, query, *, topic="news", time_range="day", max_results=5, include_domains=None) -> list[dict]:
        if not self._guard("search", 1):
            return []
        kwargs: dict[str, Any] = {"topic": topic, "time_range": time_range, "max_results": max_results,
                                  "search_depth": "basic"}
        if include_domains:
            kwargs["include_domains"] = include_domains
        try:
            resp = self._client.search(query, **kwargs)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Tavily search failed: %s", exc)
            return []
        finally:
            usage.record_tavily_call("search", 1)
        return [
            {"url": r.get("url", ""), "title": r.get("title", ""), "content": r.get("content", ""),
             "score": float(r.get("score") or 0)}
            for r in (resp or {}).get("results", []) if r.get("url")
        ]

    def extract(self, urls: list[str]) -> dict[str, str]:
        urls = [u for u in urls if u][:20]
        cost = math.ceil(len(urls) / 5) if urls else 0
        if not urls or not self._guard("extract", cost):
            return {}
        try:
            resp = self._client.extract(urls, extract_depth="basic", format="markdown")
        except Exception as exc:  # noqa: BLE001
            logger.warning("Tavily extract failed: %s", exc)
            return {}
        finally:
            usage.record_tavily_call("extract", cost)
        return {r["url"]: (r.get("raw_content") or "")[:20000] for r in (resp or {}).get("results", []) if r.get("url")}

    def research(self, query: str, timeout_s: int = 120) -> dict | None:
        if not self._guard("research", 4):
            return None
        try:
            created = self._client.research(query, model="mini", output_length="short")
            usage.record_tavily_call("research", 4)
            request_id = created.get("request_id")
            deadline = time.monotonic() + timeout_s
            while request_id and time.monotonic() < deadline:
                res = self._client.get_research(request_id)
                if res.get("status") == "completed":
                    return {"content": res.get("content"), "sources": res.get("sources", [])}
                if res.get("status") == "failed":
                    return None
                time.sleep(3)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Tavily research failed: %s", exc)
        return None


_web: WebGateway | None = None


def get_web() -> WebGateway:
    global _web
    if _web is None:
        if settings.fake_services:
            from app.demo.fakes import demo_web

            _web = demo_web()
        else:
            _web = TavilyGateway(settings.tavily_api_key)
    return _web


def set_web(gateway: WebGateway | None) -> None:
    global _web
    _web = gateway
