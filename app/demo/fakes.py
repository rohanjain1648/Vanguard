"""In-process fakes for Token Factory, Composio and Tavily.

Used by the test suite and by CHIEF_FAKE_SERVICES=1 (a keyless local mode for
looking around the UI). They implement the same small interfaces as the real
gateways and never touch the network."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Callable

import numpy as np

from app.agent.client import ChatResult, ToolCall


def _to_result(item: Any) -> ChatResult:
    if isinstance(item, ChatResult):
        return item
    if isinstance(item, str):
        return ChatResult(content=item, tool_calls=[])
    calls = [
        ToolCall(c.get("id", f"call_{i}"), c["name"], c.get("arguments", {}),
                 c.get("raw", json.dumps(c.get("arguments", {}))), c.get("parse_error"))
        for i, c in enumerate(item.get("tool_calls", []))
    ]
    return ChatResult(content=item.get("content"), tool_calls=calls)


def fake_embedding(text: str, dim: int = 64) -> list[float]:
    vec = np.zeros(dim, dtype=np.float32)
    for word in (text or "").lower().split():
        vec[int.from_bytes(hashlib.md5(word.encode()).digest()[:4], "big") % dim] += 1.0
    norm = np.linalg.norm(vec)
    return (vec / norm if norm else vec).tolist()


class FakeLLM:
    """Scripted model. Pops responses in order (ChatResult | dict | str | Exception);
    when the script is empty, falls back to `responder(kwargs)` or a plain "ok"."""

    def __init__(self, script: list | None = None, responder: Callable[[dict], Any] | None = None):
        self.script = list(script or [])
        self.responder = responder
        self.calls: list[dict] = []
        self.embeds: list[str] = []

    def chat(self, messages, **kwargs) -> ChatResult:
        record = {"messages": [dict(m) for m in messages], **kwargs}
        self.calls.append(record)
        if self.script:
            item = self.script.pop(0)
        elif self.responder:
            item = self.responder(record)
        else:
            item = "ok"
        if isinstance(item, Exception):
            raise item
        return _to_result(item)

    def embed(self, text: str) -> list[float]:
        self.embeds.append(text)
        return fake_embedding(text)


FAKE_NOTE = "(fake services mode: no model was called)"


def _demo_respond(record: dict) -> Any:
    """Plausible canned answers so every screen works without keys."""
    rf = record.get("response_format") or {}
    name = (rf.get("json_schema") or {}).get("name") or ((record.get("tool_choice") or {}).get("function") or {}).get("name")
    last = record["messages"][-1].get("content") if record["messages"] else ""
    last = last if isinstance(last, str) else ""
    if name == "candidate_scores":
        try:
            letters = sorted(json.loads(last).get("candidates", {}))
        except (ValueError, AttributeError):
            letters = []
        scores = [{"letter": l, "score": 2.5 + (hashlib.md5((l + last[:64]).encode()).digest()[0] % 20) / 10}
                  for l in letters]
        return json.dumps({"scores": scores})
    if name == "signal_judgement":
        return json.dumps({"relevant": False, "score": 0.1, "linked_commitment": "", "why": FAKE_NOTE,
                           "suggested_action": "", "action": None, "arguments": None, "draft_text": None})
    if name:
        return "{}"
    if record.get("role") == "voice" or "Rough draft" in last:
        return last.split("in their voice:", 1)[-1].strip() or "Thanks — will do."
    if record.get("tools"):
        return f"I'm running without live services right now, so I can't read your inbox or the web. {FAKE_NOTE}"
    return f"Short, warm, direct. Opens with the person's name, gets to the point in one line, signs off with a first name. {FAKE_NOTE}"


def demo_llm() -> FakeLLM:
    return FakeLLM(responder=_demo_respond)


class FakeApps:
    """Records every execute; returns canned data per slug (dict, ExecResult,
    or callable(arguments) -> data)."""

    def __init__(self, responses: dict | None = None, status: dict | None = None):
        from app.integrations.composio_gw import TOOLKITS

        self.responses = dict(responses or {})
        self.status = status or {t: "active" for t in TOOLKITS}
        self.executed: list[tuple[str, dict]] = []

    def execute(self, slug: str, arguments: dict):
        from app.integrations.composio_gw import ExecResult

        self.executed.append((slug, arguments))
        resp = self.responses.get(slug, {})
        if callable(resp):
            resp = resp(arguments)
        if isinstance(resp, ExecResult):
            return resp
        if isinstance(resp, Exception):
            return ExecResult(False, None, str(resp))
        return ExecResult(True, resp, None)

    def slugs(self) -> list[str]:
        return [s for s, _ in self.executed]

    def connection_status(self) -> dict[str, str]:
        return dict(self.status)

    def authorize(self, toolkit: str, callback_url: str) -> str:
        return f"{callback_url}?toolkit={toolkit}&fake=1"


def demo_apps() -> FakeApps:
    """Fictional inbox/calendar; writes succeed with a fake id."""
    ok = {"id": "fake-1", "note": "fake services mode: nothing was sent"}
    from app.integrations.catalog import write_slugs

    responses: dict = {slug: ok for slug in write_slugs()}
    responses.update({"GMAIL_FETCH_EMAILS": {"messages": []}, "GOOGLECALENDAR_EVENTS_LIST": {"items": []},
                      "SLACK_SEARCH_MESSAGES": {"messages": []}, "GITHUB_LIST_REPOSITORY_ISSUES": []})
    return FakeApps(responses)


class FakeWeb:
    """Canned web results: `results` maps a query substring -> list of result
    dicts (or a callable(query) -> list). Budget is a plain counter."""

    def __init__(self, results: dict | Callable | None = None, extracts: dict | None = None, budget: int = 1000):
        self.results = results or {}
        self.extracts = extracts or {}
        self.budget = budget
        self.calls: list[tuple[str, Any]] = []

    def budget_left(self) -> int:
        return self.budget

    def search(self, query, *, topic="news", time_range="day", max_results=5, include_domains=None):
        self.calls.append(("search", query))
        if self.budget <= 0:
            return []
        self.budget -= 1
        if callable(self.results):
            return list(self.results(query))[:max_results]
        for key, items in self.results.items():
            if key.lower() in query.lower():
                return list(items)[:max_results]
        return []

    def extract(self, urls):
        self.calls.append(("extract", list(urls)))
        return {u: self.extracts.get(u, f"Full text of {u}") for u in urls}

    def research(self, query, timeout_s=120):
        self.calls.append(("research", query))
        return None


def demo_web() -> FakeWeb:
    # No canned news: inventing headlines about real companies would be fabrication.
    return FakeWeb()


SYNTHETIC_DATASET = "demo:synthetic"
_SYNTH = [
    ("Can we move our call to Thursday?", "Thursday works — 2pm your time? I'll update the invite.\n\nThanks,\nSam"),
    ("Do you have a deck you could share?", "Sure — attached the short version. Happy to walk through it live.\n\nSam"),
    ("Is the API down? We're seeing timeouts.", "Looking now — we had a bad deploy at 10:05. Rolled back; should be clear. Sorry!\n\nSam"),
    ("Could you send the invoice again?", "Resent just now from billing@ — let me know if it doesn't show up.\n\nSam"),
    ("Would you be up for a podcast interview?", "Love to. Next two weeks are packed; anything after the 20th?\n\nSam"),
    ("Any update on the SSO feature?", "It's in beta — I can switch it on for your workspace today if you want to try it.\n\nSam"),
    ("We'd like to cancel our plan.", "Sorry to see you go. Done — you won't be billed again. Mind telling me what we missed?\n\nSam"),
    ("Can you intro me to your designer?", "Yes — sending an intro now, she's great.\n\nSam"),
]


def seed_fake_mode() -> None:
    """Seed the demo scenario and a small synthetic voice set (made-up text, not anyone's mail)."""
    from app.demo.reset import reset_demo
    from app.voice import dataset as ds

    reset_demo()
    pairs = [{"key": f"s{i}-{j}", "context": f"{ctx} ({j})", "reply": reply}
             for j in range(6) for i, (ctx, reply) in enumerate(_SYNTH)]
    ds.add_examples(pairs, dataset=SYNTHETIC_DATASET, source="synthetic")
