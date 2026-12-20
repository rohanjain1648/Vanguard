from types import SimpleNamespace

import pytest

from app.integrations import catalog, normalize
from app.integrations.composio_gw import ComposioGateway, ExecResult
from app.skills import all as _all_skills  # noqa: F401
from app.skills.registry import registered


class _StubSession:
    session_id = "sess-1"

    def __init__(self, result=None, exc=None):
        self.result, self.exc, self.calls = result, exc, []

    def execute(self, slug, arguments=None):
        self.calls.append((slug, arguments))
        if self.exc:
            raise self.exc
        return self.result

    def toolkits(self, toolkits=None):
        conn = SimpleNamespace(is_active=True)
        return SimpleNamespace(items=[SimpleNamespace(slug="gmail", connection=conn),
                                      SimpleNamespace(slug="slack", connection=None)])


def _gw(session):
    gw = ComposioGateway(api_key="k", user_id="founder")
    gw._session = session
    return gw


def test_execute_maps_completed_to_ok():
    res = SimpleNamespace(result_type="completed", data={"x": 1}, error=None)
    out = _gw(_StubSession(result=res)).execute("GMAIL_FETCH_EMAILS", {"query": "q"})
    assert out == ExecResult(True, {"x": 1}, None)


def test_execute_failed_result_type_is_not_ok():
    res = SimpleNamespace(result_type="failed", data=None, error="bad auth")
    out = _gw(_StubSession(result=res)).execute("GMAIL_FETCH_EMAILS", {})
    assert not out.ok and out.error == "bad auth"


def test_execute_exception_becomes_failed_result():
    out = _gw(_StubSession(exc=RuntimeError("boom"))).execute("X", {})
    assert not out.ok and "boom" in out.error


def test_connection_status_reads_toolkit_states():
    status = _gw(_StubSession()).connection_status()
    assert status["gmail"] == "active"
    assert status["slack"] == "not_connected"
    assert status["linear"] == "not_connected"


@pytest.mark.parametrize("data,expected", [
    ({}, 0),
    ({"data": {}}, 0),
    ({"data": {"messages": [{"messageId": "m1", "threadId": "t1", "sender": "Dana <a@x.com>",
                              "subject": "Hi", "messageText": "yo"}]}}, 1),
    (None, 0),
    ({"messages": "not-a-list"}, 0),
])
def test_normalize_emails_tolerates_shapes(data, expected):
    out = normalize.emails(data)
    assert len(out) == expected
    if expected:
        assert out[0]["subject"] == "Hi"
        assert out[0]["from"] == "a@x.com"
        assert out[0]["thread_id"] == "t1"


def test_normalize_events_and_issues():
    ev = normalize.events({"items": [{"id": "e1", "summary": "Acme sync", "start": {"dateTime": "2027-01-05T10:00:00Z"},
                                      "end": {"dateTime": "2027-01-05T10:30:00Z"}, "attendees": [{"email": "cto@acme.com"}]}]})
    assert ev[0]["title"] == "Acme sync" and ev[0]["attendees"] == ["cto@acme.com"]
    iss = normalize.issues({"data": [{"number": 7, "title": "Crash", "body": "b", "html_url": "u", "state": "open"}]})
    assert iss[0]["title"] == "Crash" and iss[0]["id"] == "7"


def test_validate_rejects_missing_fields():
    assert catalog.validate("email.send", {"subject": "s", "body": "b"})
    assert catalog.validate("email.send", {"to": ["a@x.com"], "subject": "s", "body": "b"}) == []
    assert catalog.validate("nope.action", {})


def test_validate_rejects_read_actions_as_writes():
    assert catalog.validate("email.list_recent", {})


def test_preview_texts():
    assert catalog.preview("slack.post_message", {"channel": "general", "text": "hello"}) == "Post in #general: hello"
    assert "Pay Vercel" in catalog.preview("linear.create_issue", {"team_id": "T", "title": "Pay Vercel", "description": ""})


def test_to_composio_github_splits_repo():
    action = catalog.WRITE_ACTIONS["github.create_issue"]
    args = action.to_composio({"repo": "acme/app", "title": "t", "body": "b"})
    assert args == {"owner": "acme", "repo": "app", "title": "t", "body": "b"}


def test_registry_has_no_write_tools():
    for name, kind in registered().items():
        assert kind in {"read", "propose"}
        assert name not in catalog.WRITE_ACTIONS
        assert not any(slug.lower() == name.lower() for slug in catalog.write_slugs())
