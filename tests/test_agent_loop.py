import json

import pytest

from app.agent import client, loop
from app.skills.registry import register, tool_specs
from tests.fakes import FakeLLM


@register(name="echo_probe", description="Echo for tests.",
          parameters={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]})
def echo_probe(text: str) -> dict:
    return {"echo": text}


@pytest.fixture
def fake():
    f = FakeLLM()
    client.set_llm(f)
    yield f
    client.set_llm(None)


def test_loop_returns_plain_answer(fake):
    fake.script = ["hello founder"]
    assert loop.run_chat("s1", "hi") == "hello founder"


def test_loop_executes_read_tool_then_answers(fake):
    fake.script = [{"tool_calls": [{"name": "echo_probe", "arguments": {"text": "ping"}}]}, "done"]
    assert loop.run_chat("s1", "use the tool") == "done"
    tool_msgs = [m for m in fake.calls[1]["messages"] if m["role"] == "tool"]
    assert json.loads(tool_msgs[0]["content"]) == {"echo": "ping"}


def test_loop_feeds_back_parse_error(fake):
    fake.script = [
        {"tool_calls": [{"name": "echo_probe", "arguments": {}, "raw": "{bad", "parse_error": "invalid JSON arguments: x"}]},
        "recovered",
    ]
    assert loop.run_chat("s1", "go") == "recovered"
    tool_msgs = [m for m in fake.calls[1]["messages"] if m["role"] == "tool"]
    assert "invalid JSON arguments" in tool_msgs[0]["content"]
    assistant = [m for m in fake.calls[1]["messages"] if m["role"] == "assistant"][0]
    assert assistant["tool_calls"][0]["function"]["arguments"] == "{}"


def test_unknown_tool_reported_not_raised(fake):
    fake.script = [{"tool_calls": [{"name": "nope", "arguments": {}}]}, "ok then"]
    assert loop.run_chat("s1", "go") == "ok then"
    tool_msgs = [m for m in fake.calls[1]["messages"] if m["role"] == "tool"]
    assert "Unknown skill" in tool_msgs[0]["content"]


def test_iteration_cap_message(fake):
    fake.responder = lambda _: {"tool_calls": [{"name": "echo_probe", "arguments": {"text": "again"}}]}
    reply = loop.run_chat("s1", "loop forever")
    assert "wasn't able to finish" in reply
    assert len(fake.calls) == loop.MAX_ITERATIONS


def test_tool_specs_filter_by_kind():
    names = {s["function"]["name"] for s in tool_specs({"read"})}
    assert "echo_probe" in names


def test_triage_sets_current_source(fake):
    seen = {}

    @register(name="source_probe", description="t", parameters={"type": "object", "properties": {}})
    def source_probe() -> dict:
        seen["source"] = loop.current_source.get()
        return {}

    fake.script = [{"tool_calls": [{"name": "source_probe", "arguments": {}}]}, "nothing to flag"]
    loop.run_triage([{"id": "m1", "type": "email", "summary": "hi"}], source="inbox")
    assert seen["source"] == "inbox"
