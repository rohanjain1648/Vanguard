"""Read skills over the live web (Tavily)."""
from __future__ import annotations

from app.integrations import tavily_gw
from app.skills.registry import register


@register(name="web_search", description="Search the live web/news. Returns titles, URLs and snippets to cite.",
          parameters={"type": "object", "properties": {
              "query": {"type": "string"},
              "topic": {"type": "string", "enum": ["news", "general", "finance"]},
              "time_range": {"type": "string", "enum": ["day", "week", "month", "year"]}},
              "required": ["query"]})
def web_search(query: str, topic: str = "news", time_range: str = "week") -> list[dict]:
    return tavily_gw.get_web().search(query, topic=topic, time_range=time_range, max_results=5)


@register(name="web_extract", description="Fetch the full text of up to 5 web pages.",
          parameters={"type": "object", "properties": {"urls": {"type": "array", "items": {"type": "string"}}},
                      "required": ["urls"]})
def web_extract(urls: list[str]) -> dict:
    pages = tavily_gw.get_web().extract(list(urls)[:5])
    return {url: text[:6000] for url, text in pages.items()}
