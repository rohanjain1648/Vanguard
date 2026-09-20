import json
from types import SimpleNamespace

import app.skills  # noqa: F401 - registers flag_item and friends
from app.agent import loop as agent_loop
from app.db import get_conn


class _FakeFunction:
    def __init__(self, name: str, arguments: str) -> None:
        self.name = name
        self.arguments = arguments


class _FakeToolCall:
    def __init__(self, call_id: str, name: str, arguments: str) -> None:
        self.id = call_id
        self.function = _FakeFunction(name, arguments)

    def model_dump(self) -> dict:
        return {
            "id": self.id,
            "type": "function",
            "function": {"name": self.function.name, "arguments": self.function.arguments},
        }


class _FakeMessage:
    def __init__(self, content: str | None = None, tool_calls: list | None = None) -> None:
        self.content = content
        self.tool_calls = tool_calls or []


def _fake_response(message: _FakeMessage):
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def test_triage_loop_executes_tool_call_and_returns_final_text(monkeypatch):
    responses = [
        _fake_response(
            _FakeMessage(
                tool_calls=[
                    _FakeToolCall(
                        "call_1",
                        "flag_item",
                        json.dumps(
                            {
                                "subject": "Contract renewal",
                                "reason": "Needs a reply by Friday",
                                "suggested_action": "Send confirmation",
                            }
                        ),
                    )
                ]
            )
        ),
        _fake_response(_FakeMessage(content="Flagged 1 item.")),
    ]

    def fake_chat_completion(messages, tools=None):
        return responses.pop(0)

    monkeypatch.setattr(agent_loop, "chat_completion", fake_chat_completion)

    summary = agent_loop.run_triage(
        [{"id": "1", "type": "email", "summary": "Contract renewal — please confirm"}]
    )

    assert summary == "Flagged 1 item."

    with get_conn() as conn:
        row = conn.execute("SELECT * FROM triage_items").fetchone()
    assert row["subject"] == "Contract renewal"
    assert row["status"] == "pending"


def test_loop_stops_after_max_iterations_without_crashing(monkeypatch):
    # The model calls a tool forever and never returns a final answer —
    # the loop must cap out gracefully rather than looping indefinitely.
    def always_tool_call(messages, tools=None):
        return _fake_response(
            _FakeMessage(
                tool_calls=[_FakeToolCall("call_x", "create_task", json.dumps({"text": "x"}))]
            )
        )

    monkeypatch.setattr(agent_loop, "chat_completion", always_tool_call)

    result = agent_loop.run_triage([{"id": "1", "type": "email", "summary": "whatever"}])

    assert "allotted steps" in result
