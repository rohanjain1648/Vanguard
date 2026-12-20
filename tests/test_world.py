import base64
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.agent import client
from app.agent.client import ChatResult
from app.config import settings
from app.db import get_conn
from app.integrations import composio_gw, tavily_gw
from app.proposals import store
from app.sweeps import briefings, world
from app.watchlist import store as wl
from app.watchlist import suggest
from tests.fakes import FakeApps, FakeLLM, FakeWeb

NOW = datetime(2027, 1, 10, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def env():
    apps = FakeApps()
    web = FakeWeb()
    llm = FakeLLM()
    composio_gw.set_apps(apps)
    tavily_gw.set_web(web)
    client.set_llm(llm)
    object.__setattr__(settings, "founder_email", "me@mystartup.io")
    yield apps, web, llm
    composio_gw.set_apps(None)
    tavily_gw.set_web(None)
    client.set_llm(None)
    object.__setattr__(settings, "founder_email", None)


def _judge(**kw):
    base = {"relevant": True, "score": 0.9, "linked_commitment": "Acme pilot sync (Calendar)", "why": "Layoffs may hit the pilot",
            "suggested_action": "Email Dana", "action": None, "arguments": None, "draft_text": None}
    base.update(kw)
    return json.dumps(base)


def test_suggest_from_email_domains_excludes_freemail(env):
    apps, _, _ = env
    msgs = [{"messageId": f"m{i}", "sender": s, "subject": "x"} for i, s in enumerate(
        ["dana@acme.com", "bob@acme.com", "x@gmail.com", "y@gmail.com", "solo@once.com", "me@mystartup.io", "me@mystartup.io"])]
    apps.responses["GMAIL_FETCH_EMAILS"] = {"messages": msgs}
    names = {(s["name"], s["kind"]) for s in suggest.suggest_targets()}
    assert ("Acme", "customer") in names
    assert not any(n.lower() in ("gmail", "once", "mystartup") for n, _ in names)


def test_suggest_vendor_from_package_json(env):
    apps, _, _ = env
    object.__setattr__(settings, "github_watch_repos", ("me/app",))
    pkg = json.dumps({"dependencies": {"stripe": "^14", "react": "18"}, "devDependencies": {"@sentry/node": "7"}})
    apps.responses["GITHUB_GET_REPOSITORY_CONTENT"] = lambda a: (
        {"content": base64.b64encode(pkg.encode()).decode(), "encoding": "base64"} if a["path"] == "package.json" else {})
    try:
        names = {(s["name"], s["kind"]) for s in suggest.suggest_targets()}
    finally:
        object.__setattr__(settings, "github_watch_repos", ())
    assert ("Stripe", "vendor") in names and ("Sentry", "vendor") in names


def test_upsert_suggestion_dedupes_case_insensitive():
    a = wl.upsert_suggestion("Acme", "customer", "2 threads")
    assert wl.upsert_suggestion("ACME", "customer", "again") is None
    assert wl.get(a)["status"] == "suggested"


def test_same_url_two_targets_one_signal(env):
    _, web, llm = env
    wl.add("Acme", "customer")
    wl.add("Acme Corp", "prospect")
    web.results = lambda q: [{"url": "https://news.com/acme?utm_source=x", "title": "Acme cuts 15%", "content": "c", "score": 0.9}]
    llm.responder = lambda _: _judge(relevant=False, score=0.1)
    first = world.run_world_sweep(NOW)
    second = world.run_world_sweep(NOW + timedelta(hours=3))
    with get_conn() as conn:
        n = conn.execute("SELECT COUNT(*) AS n FROM world_signals").fetchone()["n"]
    assert n == 1 and first["signals_new"] == 1 and second["signals_new"] == 0


def test_low_score_creates_no_proposal(env):
    _, web, llm = env
    wl.add("Acme", "customer")
    web.results = {"acme": [{"url": "https://n.com/1", "title": "Acme webinar", "content": "c", "score": 0.5}]}
    llm.responder = lambda _: _judge(score=0.4)
    assert world.run_world_sweep(NOW)["proposals"] == 0
    assert store.list() == []


def test_relevant_signal_creates_cited_proposal(env):
    apps, web, llm = env
    wl.add("Acme", "prospect", domains=["acme.com"])
    apps.responses["GOOGLECALENDAR_EVENTS_LIST"] = {"items": [{"id": "e1", "summary": "Acme pilot sync",
                                                                "start": {"dateTime": "2027-01-11T10:00:00Z"},
                                                                "attendees": [{"email": "dana@acme.com"}]}]}
    web.results = {"acme": [{"url": "https://n.com/acme-layoffs", "title": "Acme cuts 15%", "content": "c", "score": 0.9}]}
    llm.responder = lambda _: _judge(action="email.draft", arguments={"to": ["dana@acme.com"], "subject": "Thinking of you"},
                                     draft_text="Hi Dana, saw the news.")
    out = world.run_world_sweep(NOW)
    assert out["proposals"] == 1
    p = store.list()[0]
    assert p["source"] == "world" and p["toolkit_action"] == "email.draft"
    urls = [c.get("url") for c in p["citations"]]
    assert "https://n.com/acme-layoffs" in urls
    assert any("Acme pilot sync" in c.get("label", "") for c in p["citations"])
    judge_msg = [c for c in llm.calls if "commitments" in json.dumps(c["messages"])][0]
    assert "Acme pilot sync" in json.dumps(judge_msg["messages"])


def test_invalid_judge_action_falls_back_to_brief(env):
    _, web, llm = env
    wl.add("Acme", "customer")
    web.results = {"acme": [{"url": "https://n.com/2", "title": "Acme raises", "content": "c", "score": 0.9}]}
    llm.responder = lambda _: _judge(action="email.send", arguments={"subject": "no recipient"})
    assert world.run_world_sweep(NOW)["proposals"] == 1
    assert store.list()[0]["kind"] == "brief"


def test_budget_exhausted_stops_sweep(env):
    _, web, llm = env
    wl.add("Acme", "customer")
    wl.add("Globex", "competitor")
    web.budget = 0
    out = world.run_world_sweep(NOW)
    assert out["budget_exhausted"] and not [c for c in web.calls if c[0] == "search"]


def test_briefing_once_per_event(env):
    apps, web, llm = env
    start = (NOW + timedelta(hours=3)).isoformat()
    apps.responses["GOOGLECALENDAR_EVENTS_LIST"] = {"items": [
        {"id": "e9", "summary": "Northwind intro", "start": {"dateTime": start},
         "attendees": [{"email": "me@mystartup.io"}, {"email": "ceo@northwind.com"}]},
        {"id": "e10", "summary": "Internal standup", "start": {"dateTime": start}, "attendees": [{"email": "me@mystartup.io"}]},
    ]}
    web.results = {"northwind": [{"url": "https://n.com/nw", "title": "Northwind launches X", "content": "c", "score": 1}]}
    llm.responder = lambda _: "- Northwind launched X yesterday ([source](https://n.com/nw))"
    assert briefings.run_briefings(NOW) == 1
    assert briefings.run_briefings(NOW) == 0
    p = store.list()[0]
    assert p["kind"] == "brief" and "Northwind intro" in p["title"]
    assert p["citations"][0]["url"] == "https://n.com/nw"


def test_url_normalization():
    assert world.normalize_url("https://News.com/a/?utm_source=x#frag") == world.normalize_url("https://news.com/a")
