import base64
import io
import json

import pytest
from PIL import Image

from app.agent import client
from app.integrations import composio_gw, tavily_gw
from app.skills import app_skills, web_skills
from app.skills.registry import execute, registered
from tests.fakes import FakeApps, FakeLLM, FakeWeb


@pytest.fixture
def apps():
    fake = FakeApps()
    composio_gw.set_apps(fake)
    yield fake
    composio_gw.set_apps(None)


def test_read_skills_registered_as_read():
    kinds = registered()
    for name in ("list_recent_emails", "get_email_thread", "list_upcoming_events", "list_slack_mentions",
                 "list_github_issues", "read_attachment", "web_search", "web_extract"):
        assert kinds[name] == "read"


def test_list_recent_emails_calls_catalog_slug(apps):
    apps.responses["GMAIL_FETCH_EMAILS"] = {"messages": [{"messageId": "m1", "subject": "Hi", "sender": "a@x.com",
                                                          "messageText": "hello"}]}
    out = app_skills.list_recent_emails(hours_back=12)
    assert apps.slugs() == ["GMAIL_FETCH_EMAILS"]
    assert apps.executed[0][1]["query"].startswith("after:")
    assert out[0]["subject"] == "Hi"


def test_get_email_thread_truncates(apps):
    apps.responses["GMAIL_FETCH_MESSAGE_BY_THREAD_ID"] = {"messages": [{"messageId": "m1", "messageText": "x" * 20000}]}
    out = app_skills.get_email_thread("t1")
    assert len(out["messages"][0]["text"]) <= app_skills.MAX_TEXT + 20


def test_failed_read_reports_error(apps):
    apps.responses["GOOGLECALENDAR_EVENTS_LIST"] = RuntimeError("not connected")
    out = json.loads(execute("list_upcoming_events", {}))
    assert "error" in out


def test_web_search_returns_results():
    tavily_gw.set_web(FakeWeb({"acme": [{"url": "https://n.com/1", "title": "Acme raises", "content": "c", "score": 1}]}))
    try:
        out = web_skills.web_search("Acme layoffs")
    finally:
        tavily_gw.set_web(None)
    assert out[0]["title"] == "Acme raises"


def _png_b64() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


@pytest.mark.parametrize("payload_key", ["data", "attachment_data"])
def test_read_attachment_downloads_and_describes(apps, payload_key):
    apps.responses["GMAIL_GET_ATTACHMENT"] = {payload_key: _png_b64()}
    fake = FakeLLM(["Screenshot: checkout page shows error 500"])
    client.set_llm(fake)
    try:
        out = app_skills.read_attachment("m1", "a1", "bug.png", "image/png")
    finally:
        client.set_llm(None)
    assert "error 500" in out["description"]


def test_read_attachment_from_file_path(apps, tmp_path):
    path = tmp_path / "bug.png"
    path.write_bytes(base64.b64decode(_png_b64()))
    apps.responses["GMAIL_GET_ATTACHMENT"] = {"file": str(path)}
    client.set_llm(FakeLLM(["described"]))
    try:
        assert app_skills.read_attachment("m1", "a1", "bug.png", "image/png")["description"] == "described"
    finally:
        client.set_llm(None)
