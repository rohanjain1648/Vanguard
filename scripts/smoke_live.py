"""Live smoke test: one real call to each service Chief depends on.

    python scripts/smoke_live.py

Prints a PASS/FAIL table and exits non-zero if anything failed. Run it after
filling in .env and before recording the demo. It sends nothing: the Composio
check only reads your recent mail and connection status."""
from __future__ import annotations

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings  # noqa: E402
from app.db import init_db  # noqa: E402

results: list[tuple[str, bool, str]] = []


def check(name: str):
    def wrap(fn):
        try:
            detail = fn()
            results.append((name, True, str(detail or "")))
        except Exception as exc:  # noqa: BLE001 - every failure is reported, not raised
            results.append((name, False, f"{type(exc).__name__}: {exc}"[:300]))
        return fn
    return wrap


def need(value: str, env_name: str) -> None:
    if not value:
        raise RuntimeError(f"{env_name} is not set")


def main() -> int:
    init_db()
    llm_holder: dict = {}

    def llm():
        if "llm" not in llm_holder:
            need(settings.nebius_api_key, "NEBIUS_API_KEY")
            from app.agent.client import TokenFactoryLLM

            llm_holder["llm"] = TokenFactoryLLM()
        return llm_holder["llm"]

    @check("Token Factory: models available")
    def _models():
        from app.agent.client import verify_models

        ids = [m.id for m in llm().raw.models.list().data]
        problems = verify_models(ids, {"reasoner": settings.reasoner_model, "embedding": settings.embedding_model})
        if problems:
            raise RuntimeError("; ".join(problems))
        return f"{len(ids)} models; reasoner and embedding found"

    @check("Token Factory: reasoner tool call")
    def _tool():
        tool = {"type": "function", "function": {"name": "get_weekday", "description": "Return today's weekday.",
                                                 "parameters": {"type": "object", "properties": {}}}}
        out = llm().chat([{"role": "user", "content": "What weekday is it? Use the tool."}], tools=[tool])
        if not out.tool_calls:
            raise RuntimeError(f"no tool call; replied: {(out.content or '')[:80]!r}")
        return f"called {out.tool_calls[0].name}"

    @check("Token Factory: vision (Nemotron VL)")
    def _vision():
        from PIL import Image, ImageDraw

        from app.agent.client import image_part

        img = Image.new("RGB", (360, 120), "white")
        ImageDraw.Draw(img).text((20, 45), "INVOICE 4471  TOTAL $412.00", fill="black")
        buf = io.BytesIO()
        img.save(buf, "PNG")
        out = llm().chat([{"role": "user", "content": [
            {"type": "text", "text": "What is the invoice number in this image? Reply with the number only."},
            image_part(buf.getvalue(), "image/png")]}])
        if "4471" not in (out.content or ""):
            raise RuntimeError(f"expected 4471, got {(out.content or '')[:80]!r}")
        return "read the invoice number"

    @check("Token Factory: embedding")
    def _embed():
        vec = llm().embed("pilot pricing for Northwind")
        if not vec:
            raise RuntimeError("empty embedding")
        return f"{len(vec)} dimensions"

    @check("Composio: connections")
    def _composio_status():
        need(settings.composio_api_key, "COMPOSIO_API_KEY")
        from app.integrations import composio_gw

        status = composio_gw.get_apps().connection_status()
        if status.get("gmail") != "active":
            raise RuntimeError(f"Gmail not connected: {status}")
        return ", ".join(f"{k}={v}" for k, v in status.items())

    @check("Composio: read recent email")
    def _composio_read():
        need(settings.composio_api_key, "COMPOSIO_API_KEY")
        from app.integrations import composio_gw, normalize

        res = composio_gw.run("email.list_recent", {"hours_back": 72})
        if not res.ok:
            raise RuntimeError(res.error)
        return f"{len(normalize.emails(res.data))} messages in the last 72h"

    @check("Tavily: news search")
    def _tavily():
        need(settings.tavily_api_key, "TAVILY_API_KEY")
        from app.integrations.tavily_gw import TavilyGateway

        hits = TavilyGateway(settings.tavily_api_key).search("Nebius AI", topic="news", time_range="week", max_results=3)
        if not hits:
            raise RuntimeError("no results (check the key and daily credit cap)")
        return f"{len(hits)} results"

    width = max(len(n) for n, _, _ in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<{width}}  {detail}")
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"\n{len(results) - failed}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
