import json

import pytest

from app.agent import client
from app.db import get_conn
from app.proposals import executor, store
from app.voice import dataset as ds
from app.voice import pack, style
from tests.fakes import FakeLLM


@pytest.fixture
def llm():
    fake = FakeLLM()
    client.set_llm(fake)
    yield fake
    client.set_llm(None)


def _seed(n, dataset="rohan"):
    pairs = [{"context": f"Question {i} about pricing and the pilot timeline",
              "reply": f"Hey — short answer {i}: yes. Cheers, R", "key": f"k{i}"} for i in range(n)]
    ds.add_examples(pairs, dataset=dataset, source="sent_history")


def test_retrieve_never_returns_test_split(llm):
    _seed(50)
    test_keys = {e["key"] for e in ds.examples("rohan", "test")}
    got = style.retrieve("rohan", "Question about pricing", k=10)
    assert got and not ({g["key"] for g in got} & test_keys)


def test_build_style_card_uses_train_only(llm):
    _seed(30)
    llm.script = ["Short, warm, signs off 'Cheers, R'."]
    version = style.build_style_card("rohan")
    assert version == 1
    sent = json.dumps(llm.calls[0]["messages"])
    for e in ds.examples("rohan", "test"):
        assert e["reply"] not in sent
    assert style.current_style_card("rohan")["text"].startswith("Short, warm")


def test_compose_prompt_contains_style_card_and_examples(llm):
    _seed(30)
    llm.script = ["CARD TEXT", "Hey Dana — Thursday works. Cheers, R"]
    style.build_style_card("rohan")
    text, version = style.compose_in_voice("Dana: can we meet Thursday?", "Yes Thursday is fine")
    assert text == "Hey Dana — Thursday works. Cheers, R"
    assert version == "style:v1"
    prompt = json.dumps(llm.calls[-1]["messages"])
    assert "CARD TEXT" in prompt and "short answer" in prompt and "can we meet Thursday" in prompt


def test_compose_without_data_returns_none_version(llm):
    assert style.compose_in_voice("ctx", "rough draft") == ("rough draft", "none")
    assert llm.calls == []


def test_compose_failure_falls_back_to_rough(llm):
    _seed(30)
    llm.script = ["CARD", RuntimeError("model down")]
    style.build_style_card("rohan")
    assert style.compose_in_voice("ctx", "rough") == ("rough", "none")


def test_refresh_after_20_examples(llm):
    llm.responder = lambda _: "card"
    _seed(19)
    assert not style.maybe_refresh_style_card("rohan")
    _seed(25)
    assert style.maybe_refresh_style_card("rohan")
    assert not style.maybe_refresh_style_card("rohan")


def test_pack_roundtrip(llm, tmp_path):
    _seed(12)
    llm.script = ["card v1"]
    style.build_style_card("rohan")
    path = tmp_path / "pack.json"
    pack.export_pack("rohan", str(path))
    with get_conn() as conn:
        conn.execute("DELETE FROM voice_examples")
        conn.execute("DELETE FROM voice_style_cards")
    pack.import_pack(str(path))
    assert ds.counts("rohan")["total"] == 12
    assert style.current_style_card("rohan")["text"] == "card v1"


def test_proposal_draft_goes_through_voice(llm, monkeypatch):
    _seed(30)
    llm.script = ["CARD", "Hey Dana — composed in voice. Cheers, R"]
    style.build_style_card("rohan")
    monkeypatch.setattr(store, "voice_hook", style.voice_hook)
    pid = store.create(source="inbox", kind="action", title="Reply", why="w", citations=[], action="email.draft",
                       arguments={"to": ["dana@acme.com"], "subject": "Re"}, draft_text="rough", context_text="Dana asks")
    p = store.get(pid)
    assert p["draft_text"] == "Hey Dana — composed in voice. Cheers, R"
    assert p["arguments"]["body"] == p["draft_text"] and p["voice_version"] == "style:v1"


def test_feedback_hook_adds_example_and_refreshes(llm, monkeypatch):
    llm.responder = lambda _: "card"
    monkeypatch.setattr(executor, "feedback_hook", style.feedback_hook)
    executor.feedback_hook("Dana: pricing?", "Hey Dana — $500/mo. Cheers, R")
    assert ds.counts("rohan")["total"] == 1
