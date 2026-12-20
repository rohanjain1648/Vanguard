from types import SimpleNamespace

from app import usage
from app.agent import client
from app.agent.client import ChatResult, ToolCall, image_part, parse_tool_call, structured, verify_models
from tests.fakes import FakeLLM


def test_tool_call_bad_json_sets_parse_error():
    tc = parse_tool_call("c1", "web_search", "{oops")
    assert tc.arguments == {}
    assert tc.parse_error
    assert tc.raw_arguments == "{oops"


def test_tool_call_non_object_json_is_parse_error():
    assert parse_tool_call("c1", "x", "[1,2]").parse_error


def test_response_conversion_from_openai_shape():
    msg = SimpleNamespace(
        content=None,
        tool_calls=[SimpleNamespace(id="t1", function=SimpleNamespace(name="f", arguments='{"a": 1}'))],
    )
    resp = SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=None)
    result = client.to_chat_result(resp)
    assert result.tool_calls[0].arguments == {"a": 1}
    am = result.assistant_message()
    assert am["role"] == "assistant"
    assert am["tool_calls"][0]["function"]["arguments"] == '{"a": 1}'


def test_image_part_data_uri():
    part = image_part(b"\x89PNG", "image/png")
    assert part["type"] == "image_url"
    assert part["image_url"]["url"].startswith("data:image/png;base64,")


def test_structured_falls_back_to_forced_tool():
    fake = FakeLLM([
        ChatResult(content="not json", tool_calls=[]),
        ChatResult(content=None, tool_calls=[ToolCall("t", "judge", {"x": 1}, '{"x": 1}', None)]),
    ])
    client.set_llm(fake)
    try:
        out = structured([{"role": "user", "content": "q"}], "judge", {"type": "object", "properties": {"x": {"type": "number"}}})
    finally:
        client.set_llm(None)
    assert out == {"x": 1}
    assert fake.calls[0]["response_format"]["type"] == "json_schema"
    assert fake.calls[1]["tool_choice"]["function"]["name"] == "judge"


def test_structured_parses_json_content_first_try():
    fake = FakeLLM([ChatResult(content='```json\n{"x": 2}\n```', tool_calls=[])])
    client.set_llm(fake)
    try:
        assert structured([{"role": "user", "content": "q"}], "j", {"type": "object"}) == {"x": 2}
    finally:
        client.set_llm(None)
    assert len(fake.calls) == 1


def test_verify_models_suggests_close_match():
    problems = verify_models(
        ["nvidia/Nemotron-3.5-Super-VL", "BAAI/bge-en-icl"],
        {"reasoner": "nvidia/nemotron-3.5-super-vl", "embedding": "BAAI/bge-en-icl"},
    )
    assert len(problems) == 1
    assert "nvidia/Nemotron-3.5-Super-VL" in problems[0]


def test_usage_summary_counts_calls():
    usage.record_model_call("reasoner", "m", 10, 5, 100, True)
    usage.record_model_call("embedding", "e", 3, 0, 20, False)
    s = usage.summary()
    assert s["calls"] == 2
    assert s["by_role"]["reasoner"] == 1
    assert s["prompt_tokens"] == 13
