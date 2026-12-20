import pytest
from fastapi.testclient import TestClient

from app.agent import client as llm_client
from app.config import settings
from app.integrations import composio_gw, tavily_gw
from app.main import create_app
from app.proposals import store
from app.voice import dataset as ds
from tests.fakes import FakeApps, FakeLLM, FakeWeb

SENTINEL = "ZEBRA-PRIVATE-PHRASE"


@pytest.fixture
def fakes():
    apps, web, llm = FakeApps(), FakeWeb(), FakeLLM(responder=lambda _: "hello from Chief")
    composio_gw.set_apps(apps)
    tavily_gw.set_web(web)
    llm_client.set_llm(llm)
    yield apps, web, llm
    composio_gw.set_apps(None)
    tavily_gw.set_web(None)
    llm_client.set_llm(None)


@pytest.fixture
def app(fakes):
    return create_app()


def _login(app, password):
    c = TestClient(app)
    r = c.post("/login", data={"password": password}, follow_redirects=False)
    assert r.status_code == 303
    return c


def test_health_public(app):
    assert TestClient(app).get("/health").json()["status"] == "ok"


def test_pages_require_login(app):
    c = TestClient(app)
    assert c.get("/", follow_redirects=False).headers["location"] == "/login"
    assert c.get("/api/proposals").status_code == 401


def test_owner_and_judge_login(app):
    assert _login(app, "owner-pw").get("/api/me").json()["role"] == "owner"
    assert _login(app, "judge-pw").get("/api/me").json()["role"] == "judge"
    bad = TestClient(app).post("/login", data={"password": "nope"}, follow_redirects=False)
    assert bad.status_code == 401


def test_judge_cannot_finetune_or_eval(app):
    c = _login(app, "judge-pw")
    assert c.post("/api/voice/finetune", json={}).status_code == 403
    assert c.post("/api/voice/eval", json={}).status_code == 403
    assert c.post("/api/demo/reset").status_code == 403
    assert c.post("/api/sweeps/world/run").status_code == 403


def test_approve_conflict_returns_409(app, fakes):
    pid = store.create(source="inbox", kind="action", title="t", why="w", citations=[], action="slack.post_message",
                       arguments={"channel": "c", "text": "x"}, draft_text=None, context_text=None)
    c = _login(app, "owner-pw")
    assert c.post(f"/api/proposals/{pid}/approve", json={}).json()["status"] == "executed"
    assert c.post(f"/api/proposals/{pid}/approve", json={}).status_code == 409
    assert c.post("/api/proposals/9999/approve", json={}).status_code == 404


def test_judge_approve_is_tagged_judge(app, fakes):
    pid = store.create(source="inbox", kind="action", title="t", why="w", citations=[], action="email.draft",
                       arguments={"to": ["x@stranger.com"], "subject": "s"}, draft_text="b", context_text="ctx")
    out = _login(app, "judge-pw").post(f"/api/proposals/{pid}/approve", json={"mode": "send"}).json()
    assert out["result"]["action"] == "email.draft"
    assert ds.counts("rohan")["total"] == 0


def test_voice_api_has_no_example_text(app):
    ds.add_examples([{"context": f"ctx {SENTINEL}", "reply": f"reply {SENTINEL} long enough", "key": "k1"}],
                    dataset="rohan", source="sent_history")
    body = _login(app, "owner-pw").get("/api/voice").text
    assert SENTINEL not in body and '"total":1' in body.replace(" ", "")


def test_judge_chat_rate_limited(app):
    object.__setattr__(settings, "judge_chat_per_hour", 2)
    try:
        c = _login(app, "judge-pw")
        assert c.post("/api/chat", json={"message": "hi"}).json()["reply"] == "hello from Chief"
        assert c.post("/api/chat", json={"message": "hi"}).status_code == 200
        assert c.post("/api/chat", json={"message": "hi"}).status_code == 429
        assert _login(app, "owner-pw").post("/api/chat", json={"message": "hi"}).status_code == 200
    finally:
        object.__setattr__(settings, "judge_chat_per_hour", 20)


def test_demo_reset_restores_seed(app, fakes):
    c = _login(app, "owner-pw")
    first = c.post("/api/demo/reset").json()
    seeds = [p for p in store.list() if p["seed"]]
    assert len(seeds) == first["seed_proposals"] >= 3
    judge = _login(app, "judge-pw")
    judge.post(f"/api/proposals/{seeds[0]['id']}/dismiss", json={"reason": "meh"})
    c.post("/api/demo/reset")
    assert len([p for p in store.list() if p["seed"]]) == first["seed_proposals"]
    targets = c.get("/api/watchlist").json()["targets"]
    assert any(t["status"] == "active" for t in targets)


def test_connections_and_usage(app):
    c = _login(app, "owner-pw")
    assert c.get("/api/connections").json()["status"]["gmail"] == "active"
    assert "calls" in c.get("/api/usage").json()


def test_watchlist_add_and_mute(app):
    c = _login(app, "owner-pw")
    tid = c.post("/api/watchlist", json={"name": "Globex", "kind": "competitor"}).json()["id"]
    c.post(f"/api/watchlist/{tid}/status", json={"status": "muted"})
    t = [t for t in c.get("/api/watchlist").json()["targets"] if t["id"] == tid][0]
    assert t["status"] == "muted"
    assert c.post("/api/watchlist", json={"name": "X", "kind": "nonsense"}).status_code == 422


def test_dashboard_renders_tabs_for_owner(app):
    c = _login(app, "owner-pw")
    html = c.get("/").text
    for tab in ("Today", "Watchlist", "Voice", "Chat", "Connections"):
        assert f'data-tab="{tab.lower()}"' in html
    assert "Runs on Nebius" in html
    assert 'data-owner-only' in html
    assert "Demo mode" not in html


def test_dashboard_hides_owner_controls_for_judge(app):
    c = _login(app, "judge-pw")
    html = c.get("/").text
    assert "Demo mode — sends go only to test inboxes; resets nightly" in html
    assert 'data-owner-only' not in html
    assert 'data-role="judge"' in html
