"""Regression tests for the final whole-branch review findings."""
import io
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.agent import client as llm_client
from app.agent.loop import current_actor
from app.config import load_settings, settings
from app.integrations import composio_gw, normalize, tavily_gw, vision
from app.integrations.composio_gw import ExecResult
from app.proposals import executor, store
from app.sweeps import inbox, world
from app.voice import eval as veval
from app.watchlist import store as wl
from tests.fakes import FakeApps, FakeLLM, FakeWeb

NOW = datetime(2027, 1, 10, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def fakes():
    apps, web, llm = FakeApps(), FakeWeb(), FakeLLM(responder=lambda _: "ok")
    composio_gw.set_apps(apps)
    tavily_gw.set_web(web)
    llm_client.set_llm(llm)
    yield apps, web, llm
    composio_gw.set_apps(None)
    tavily_gw.set_web(None)
    llm_client.set_llm(None)
    executor.feedback_hook = lambda c, t: None


def _set(name, value):
    object.__setattr__(settings, name, value)


# C1 ---------------------------------------------------------------------------
def _triaged_ids(llm):
    ids = []
    for c in llm.calls:
        if c["messages"][0]["role"] == "system" and "background sweep" in c["messages"][0]["content"]:
            ids += [i["id"] for i in json.loads(c["messages"][1]["content"].split(":\n", 1)[1])]
    return ids


def test_inbox_email_triaged_once_across_sweeps(fakes):
    apps, _, llm = fakes
    apps.status = {"gmail": "active"}
    apps.responses["GMAIL_FETCH_EMAILS"] = {"messages": [{"messageId": "m1", "threadId": "t1", "sender": "a@acme.com",
                                                          "subject": "S", "messageText": "hi"}]}
    inbox.run_inbox_sweep(NOW)
    inbox.run_inbox_sweep(NOW + timedelta(minutes=15))
    assert _triaged_ids(llm) == ["m1"]


def test_inbox_sweep_skips_when_already_running(fakes):
    apps, _, llm = fakes
    with inbox._LOCK:
        out = inbox.run_inbox_sweep(NOW)
    assert out["skipped"] == "already running"


# I1 ---------------------------------------------------------------------------
def test_app_refuses_default_session_secret():
    from app.main import create_app

    old = settings.session_secret
    try:
        _set("session_secret", "change-me")
        with pytest.raises(RuntimeError, match="SESSION_SECRET"):
            create_app()
    finally:
        _set("session_secret", old)


# I2 ---------------------------------------------------------------------------
def _email_proposal(seed=False):
    return store.create(source="inbox", kind="action", title="Reply", why="w", citations=[], action="email.draft",
                        arguments={"to": ["x@acme.com"], "subject": "Re"}, draft_text="Hello there",
                        context_text="original message", seed=seed)


def test_judge_edit_never_becomes_voice_data_even_after_owner_retry(fakes):
    apps, _, _ = fakes
    captured = []
    executor.feedback_hook = lambda c, t: captured.append(t)
    pid = _email_proposal()
    apps.responses["GMAIL_CREATE_EMAIL_DRAFT"] = ExecResult(False, None, "boom")
    executor.approve(pid, actor="judge", mode="draft", edited_draft="JUDGE WROTE THIS")
    apps.responses["GMAIL_CREATE_EMAIL_DRAFT"] = {"id": "d1"}
    assert executor.retry(pid, actor="owner")["status"] == "executed"
    assert captured == []


def test_seed_proposal_never_becomes_voice_data(fakes):
    captured = []
    executor.feedback_hook = lambda c, t: captured.append(t)
    pid = _email_proposal(seed=True)
    executor.approve(pid, actor="owner", mode="draft")
    assert captured == []


# I3 ---------------------------------------------------------------------------
def test_bad_edited_arguments_fail_cleanly_not_stuck(fakes):
    pid = _email_proposal()
    out = executor.approve(pid, actor="judge", mode="send", edited_arguments={"to": [1], "subject": "Re"})
    assert out["status"] == "failed"


def test_unexpected_executor_error_marks_failed(fakes, monkeypatch):
    pid = _email_proposal()
    monkeypatch.setattr(composio_gw, "run", lambda *a: (_ for _ in ()).throw(ValueError("weird")))
    out = executor.approve(pid, actor="owner", mode="draft")
    assert out["status"] == "failed" and "weird" in out["result"]["error"]


# I4 ---------------------------------------------------------------------------
def test_citations_are_sanitised():
    pid = store.create(source="chat", kind="brief", title="t", why="w", citations="not a list", action=None,
                       arguments=None, draft_text=None, context_text=None)
    assert store.get(pid)["citations"] == []
    pid = store.create(source="chat", kind="brief", title="t", why="w", action=None, arguments=None, draft_text=None,
                       context_text=None, citations=[{"label": "evil", "url": "javascript:alert(1)"},
                                                     {"label": "ok", "url": "https://n.com/a"}, "junk", {"url": 5}])
    assert store.get(pid)["citations"] == [{"label": "evil"}, {"label": "ok", "url": "https://n.com/a"}]


# I5 ---------------------------------------------------------------------------
def test_huge_pdf_page_renders_at_bounded_scale(monkeypatch):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument.new()
    pdf.new_page(14400, 14400)
    buf = io.BytesIO()
    pdf.save(buf)
    scales = []
    original = pdfium.PdfPage.render

    def spy(self, *a, **kw):
        scales.append(kw.get("scale", 1))
        return original(self, *a, **kw)

    monkeypatch.setattr(pdfium.PdfPage, "render", spy)
    images = vision.attachment_images(buf.getvalue(), "application/pdf")
    assert images and scales and 14400 * scales[0] <= vision.MAX_SIDE + 1


# I6 ---------------------------------------------------------------------------
def _row(c, j, cos):
    return {"candidate": c, "judge_mean": j, "cosine_mean": cos}


def test_baseline_is_never_promoted():
    assert veval.promote_if_better("d", [_row("style_card", 3.0, 0.5), _row("baseline", 4.0, 0.7)]) is None


def test_finetuned_not_promoted_without_serving_endpoint():
    _set("voice_endpoint_model", "")
    assert veval.promote_if_better("d", [_row("style_card", 3.0, 0.5), _row("finetuned", 4.0, 0.7)]) is None


# I7 ---------------------------------------------------------------------------
def test_fake_mode_uses_separate_db(monkeypatch):
    monkeypatch.setenv("CHIEF_FAKE_SERVICES", "1")
    monkeypatch.delenv("DB_PATH", raising=False)
    assert load_settings().db_path == "data/fake.db"


# I8 ---------------------------------------------------------------------------
def test_judge_calendar_attendees_limited_to_allowlist(fakes):
    apps, _, _ = fakes
    pid = store.create(source="calendar", kind="action", title="Meet", why="w", citations=[],
                       action="calendar.create_event", draft_text=None, context_text=None,
                       arguments={"title": "Sync", "start_iso": "2027-01-11T10:00:00Z", "end_iso": "2027-01-11T10:30:00Z",
                                  "attendees": ["judge-inbox@example.com"]})
    out = executor.approve(pid, actor="judge", edited_arguments={
        "title": "Sync", "start_iso": "2027-01-11T10:00:00Z", "end_iso": "2027-01-11T10:30:00Z",
        "attendees": ["judge-inbox@example.com", "stranger@else.com"]})
    sent = json.dumps(apps.executed[-1][1])
    assert "stranger@else.com" not in sent and "judge-inbox@example.com" in sent
    assert "allowlist" in out["result"]["notice"]


# I9 ---------------------------------------------------------------------------
def test_seed_proposals_do_not_claim_model_output():
    from app.demo.scenario import SEED_PROPOSALS

    for p in SEED_PROPOSALS:
        assert "Nemotron" not in p["why"]


# promoted minors ---------------------------------------------------------------
def test_non_numeric_judge_score_does_not_abort_world_sweep(fakes):
    _, web, llm = fakes
    wl.add("Acme", "customer")
    wl.add("Beta", "customer")
    web.results = lambda q: [{"url": f"https://n.com/{q.split()[0]}", "title": "t", "content": "c", "score": 0.9}]
    llm.responder = lambda _: json.dumps({"relevant": True, "score": "high", "linked_commitment": "x", "why": "w",
                                          "suggested_action": "", "action": None, "arguments": None, "draft_text": None})
    out = world.run_world_sweep(NOW)
    assert out["signals_new"] == 2


def test_non_numeric_attachment_size_does_not_raise():
    msgs = normalize.emails({"messages": [{"messageId": "m", "attachmentList": [{"attachmentId": "a", "size": "12KB"}]}]})
    assert msgs[0]["attachments"][0]["size"] == 0


def test_non_ascii_password_is_rejected_not_500(fakes):
    from app.main import create_app

    r = TestClient(create_app()).post("/login", data={"password": "é"}, follow_redirects=False)
    assert r.status_code == 401


def test_judge_chat_cannot_write_owner_memory(fakes):
    from app import memory
    from app.skills import registry
    import app.skills.all  # noqa: F401

    token = current_actor.set("judge")
    try:
        registry.execute("remember_fact", {"text": "judge planted this"})
    finally:
        current_actor.reset(token)
    assert memory.list_facts() == []
