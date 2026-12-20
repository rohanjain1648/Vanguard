import base64
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.agent import client
from app.db import kv_get, kv_set
from app.integrations import composio_gw, vision
from app.integrations.composio_gw import ExecResult
from app.sweeps import inbox
from tests.fakes import FakeApps, FakeLLM

NOW = datetime(2027, 1, 10, 12, 0, tzinfo=timezone.utc)


def _email(i, text="Can we move our call?", attachments=None):
    return {"messageId": f"m{i}", "threadId": f"t{i}", "sender": f"p{i}@acme.com", "subject": f"S{i}",
            "messageText": text, "attachmentList": attachments or []}


@pytest.fixture
def env():
    apps = FakeApps({"GMAIL_FETCH_EMAILS": {"messages": [_email(1)]}})
    llm = FakeLLM(responder=lambda _: "nothing to flag")
    composio_gw.set_apps(apps)
    client.set_llm(llm)
    yield apps, llm
    composio_gw.set_apps(None)
    client.set_llm(None)


def _triage_payloads(llm):
    return [json.loads(c["messages"][1]["content"].split(":\n", 1)[1]) for c in llm.calls
            if c["messages"][0]["role"] == "system" and "background sweep" in c["messages"][0]["content"]]


def test_sweep_calls_triage_with_items(env):
    apps, llm = env
    out = inbox.run_inbox_sweep(NOW)
    assert out["ok"] and out["items"] >= 1
    items = _triage_payloads(llm)[0]
    assert items[0]["subject"] == "S1" and items[0]["type"] == "email"
    assert kv_get("last_inbox_sweep") == NOW.isoformat()


def test_checkpoint_not_advanced_on_failure(env):
    apps, _ = env
    apps.responses["GMAIL_FETCH_EMAILS"] = ExecResult(False, None, "token expired")
    before = (NOW - timedelta(hours=2)).isoformat()
    kv_set("last_inbox_sweep", before)
    out = inbox.run_inbox_sweep(NOW)
    assert not out["ok"]
    assert kv_get("last_inbox_sweep") == before


def test_big_email_and_attachments_bounded(env, monkeypatch):
    apps, llm = env
    atts = [{"attachmentId": f"a{i}", "filename": f"f{i}.png", "mimeType": "image/png", "size": 1000} for i in range(4)]
    atts.insert(0, {"attachmentId": "huge", "filename": "huge.pdf", "mimeType": "application/pdf", "size": 9 * 1024 * 1024})
    apps.responses["GMAIL_FETCH_EMAILS"] = {"messages": [_email(1, text="y" * 50000, attachments=atts)]}
    apps.responses["GMAIL_GET_ATTACHMENT"] = {"data": base64.b64encode(b"img").decode()}
    described = []
    monkeypatch.setattr(vision, "describe_attachment", lambda data, mime, name: described.append(name) or f"note {name}")
    out = inbox.run_inbox_sweep(NOW)
    assert out["ok"]
    assert len(described) <= vision.MAX_ATTACHMENTS and "huge.pdf" not in described
    item = _triage_payloads(llm)[0][0]
    assert len(item["text"]) <= 6000 + 20
    assert item["attachment_notes"][0].startswith("f0.png: note")


def test_skips_when_not_connected(env):
    apps, llm = env
    apps.status["gmail"] = "not_connected"
    out = inbox.run_inbox_sweep(NOW)
    assert out["skipped"] and llm.calls == []


def test_seen_slack_messages_not_retriaged(env):
    apps, llm = env
    apps.responses["GMAIL_FETCH_EMAILS"] = {"messages": []}
    apps.responses["SLACK_SEARCH_MESSAGES"] = {"messages": {"matches": [{"ts": "1.1", "text": "@founder prod is down",
                                                                         "channel": {"name": "eng"}}]}}
    inbox.run_inbox_sweep(NOW)
    inbox.run_inbox_sweep(NOW + timedelta(minutes=15))
    slack_batches = [p for p in _triage_payloads(llm) if p and p[0]["type"] == "slack"]
    assert len(slack_batches) == 1
