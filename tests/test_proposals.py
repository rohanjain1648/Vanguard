import json

import pytest

from app.agent import loop
from app.db import get_conn
from app.integrations import composio_gw
from app.integrations.composio_gw import ExecResult
from app.proposals import executor, store
from app.proposals.executor import Conflict
from app.skills import propose_skills
from tests.fakes import FakeApps


@pytest.fixture
def apps():
    fake = FakeApps()
    composio_gw.set_apps(fake)
    yield fake
    composio_gw.set_apps(None)


def _slack(**kw):
    return store.create(source="inbox", kind="action", title="Tell the team", why="because",
                        citations=[{"label": "email"}], action="slack.post_message",
                        arguments={"channel": "general", "text": "hello"}, draft_text=None, context_text=None, **kw)


def _email(to="dana@acme.com"):
    return store.create(source="world", kind="action", title="Reply to Dana", why="news", citations=[],
                        action="email.draft", arguments={"to": [to], "subject": "Re: pilot"},
                        draft_text="Hi Dana, quick note.", context_text="Dana: can we talk pricing?")


def test_create_rejects_read_action():
    with pytest.raises(ValueError):
        store.create(source="inbox", kind="action", title="t", why="w", citations=[], action="email.list_recent",
                     arguments={}, draft_text=None, context_text=None)


def test_create_rejects_invalid_arguments():
    with pytest.raises(ValueError, match="to"):
        store.create(source="inbox", kind="action", title="t", why="w", citations=[], action="email.send",
                     arguments={"subject": "s"}, draft_text="b", context_text=None)


def test_create_sets_preview_and_draft_body():
    p = store.get(_email())
    assert p["preview_text"].startswith("Save Gmail draft to dana@acme.com")
    assert p["arguments"]["body"] == "Hi Dana, quick note."
    assert p["status"] == "pending"


def test_list_omits_context_text():
    _email()
    assert "context_text" not in store.list()[0]


def test_approve_executes_mapped_slug(apps):
    pid = _slack()
    out = executor.approve(pid, actor="owner")
    assert out["status"] == "executed"
    slug, args = apps.executed[0]
    assert slug == "SLACK_SEND_MESSAGE" and args == {"channel": "general", "text": "hello"}


def test_approve_uses_edits(apps):
    pid = _slack()
    executor.approve(pid, actor="owner", edited_arguments={"channel": "sales", "text": "hello"}, edited_draft="edited text")
    assert apps.executed[0][1] == {"channel": "sales", "text": "edited text"}
    with get_conn() as conn:
        decision = conn.execute("SELECT decision FROM feedback_events").fetchone()["decision"]
    assert decision == "edit"


def test_email_mode_send_switches_action(apps):
    executor.approve(_email(), actor="owner", mode="send")
    assert apps.slugs() == ["GMAIL_SEND_EMAIL"]


def test_double_approve_conflicts(apps):
    pid = _slack()
    executor.approve(pid, actor="owner")
    with pytest.raises(Conflict):
        executor.approve(pid, actor="owner")
    assert len(apps.executed) == 1


def test_judge_send_outside_allowlist_downgrades_to_draft(apps):
    out = executor.approve(_email("stranger@elsewhere.com"), actor="judge", mode="send")
    assert apps.slugs() == ["GMAIL_CREATE_EMAIL_DRAFT"]
    assert "allowlist" in out["result"]["notice"]


def test_judge_send_to_allowlisted_inbox_sends(apps):
    executor.approve(_email("judge-inbox@example.com"), actor="judge", mode="send")
    assert apps.slugs() == ["GMAIL_SEND_EMAIL"]


def test_failed_execution_marks_failed_and_retry_works(apps):
    apps.responses["SLACK_SEND_MESSAGE"] = ExecResult(False, None, "channel_not_found")
    pid = _slack()
    out = executor.approve(pid, actor="owner")
    assert out["status"] == "failed" and "channel_not_found" in out["result"]["error"]
    apps.responses["SLACK_SEND_MESSAGE"] = {"ok": True}
    assert executor.retry(pid, actor="owner")["status"] == "executed"
    with pytest.raises(Conflict):
        executor.retry(pid, actor="owner")


def test_dismiss_records_feedback_with_actor():
    pid = _slack()
    executor.dismiss(pid, actor="judge", reason="not relevant")
    assert store.get(pid)["status"] == "dismissed"
    with get_conn() as conn:
        row = conn.execute("SELECT decision, reason, actor FROM feedback_events").fetchone()
    assert tuple(row) == ("dismiss", "not relevant", "judge")


def test_judge_approve_does_not_capture_voice(apps, monkeypatch):
    captured = []
    monkeypatch.setattr(executor, "feedback_hook", lambda ctx, text: captured.append((ctx, text)))
    executor.approve(_email("judge-inbox@example.com"), actor="judge")
    assert captured == []
    executor.approve(_email(), actor="owner", edited_draft="Hi Dana — sure, Thursday works.")
    assert captured == [("Dana: can we talk pricing?", "Hi Dana — sure, Thursday works.")]


def test_brief_approve_is_acknowledge(apps):
    pid = store.create(source="world", kind="brief", title="Acme news", why="w", citations=[], action=None,
                       arguments=None, draft_text="- point", context_text=None)
    assert executor.approve(pid, actor="owner")["status"] == "executed"
    assert apps.executed == []


def test_propose_action_skill_tags_source_and_reports_errors():
    token = loop.current_source.set("slack")
    try:
        ok = json.loads(json.dumps(propose_skills.propose_action(
            action="slack.post_message", title="t", why="w", arguments={"channel": "c", "text": "x"})))
        bad = propose_skills.propose_action(action="email.send", title="t", why="w", arguments={})
    finally:
        loop.current_source.reset(token)
    assert store.get(ok["proposal_id"])["source"] == "slack"
    assert "error" in bad


def test_propose_action_accepts_json_string_arguments():
    out = propose_skills.propose_action(action="slack.post_message", title="t", why="w",
                                        arguments='{"channel": "c", "text": "x"}')
    assert "proposal_id" in out
