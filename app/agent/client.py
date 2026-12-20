"""Model gateway for Nebius Token Factory (OpenAI-compatible API).

Everything model-related goes through the `LLM` protocol so the rest of the
app never touches SDK or model-slug details, and tests / fake-services mode
swap in `FakeLLM` with `set_llm`. Roles map to models:
  reasoner  -> Nemotron 3.5 Super VL (tool use + vision)  [NEBIUS_REASONER_MODEL]
  voice     -> fine-tuned endpoint when configured, else the reasoner
  embedding -> NEBIUS_EMBEDDING_MODEL
"""
from __future__ import annotations

import base64
import difflib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.config import settings

logger = logging.getLogger("llm")


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict
    raw_arguments: str
    parse_error: str | None = None


@dataclass
class ChatResult:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)

    def assistant_message(self) -> dict:
        msg: dict[str, Any] = {"role": "assistant", "content": self.content or ""}
        if self.tool_calls:
            msg["tool_calls"] = [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.name, "arguments": "{}" if tc.parse_error else tc.raw_arguments}}
                for tc in self.tool_calls
            ]
        return msg


class LLM(Protocol):
    def chat(self, messages: list[dict], *, tools: list[dict] | None = None, tool_choice: Any = None,
             response_format: dict | None = None, role: str = "reasoner", model: str | None = None,
             temperature: float | None = None) -> ChatResult: ...

    def embed(self, text: str) -> list[float]: ...


def parse_tool_call(call_id: str, name: str, raw: str | None) -> ToolCall:
    raw = raw or "{}"
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        return ToolCall(call_id, name, {}, raw, f"invalid JSON arguments: {exc}")
    if not isinstance(parsed, dict):
        return ToolCall(call_id, name, {}, raw, "invalid JSON arguments: expected an object")
    return ToolCall(call_id, name, parsed, raw, None)


def to_chat_result(response: Any) -> ChatResult:
    msg = response.choices[0].message
    calls = [
        parse_tool_call(tc.id, tc.function.name, tc.function.arguments)
        for tc in (getattr(msg, "tool_calls", None) or [])
    ]
    return ChatResult(content=msg.content, tool_calls=calls)


class TokenFactoryLLM:
    def __init__(self) -> None:
        from openai import OpenAI

        self._client = OpenAI(base_url=settings.nebius_base_url, api_key=settings.nebius_api_key or "missing",
                              timeout=120)

    @property
    def raw(self):  # the OpenAI client, for files / fine-tuning / models.list
        return self._client

    def _model_for(self, role: str) -> str:
        if role == "voice" and settings.voice_endpoint_model:
            return settings.voice_endpoint_model
        return settings.reasoner_model

    def chat(self, messages, *, tools=None, tool_choice=None, response_format=None, role="reasoner",
             model=None, temperature=None) -> ChatResult:
        from openai import APIError, APITimeoutError

        kwargs: dict[str, Any] = {"model": model or self._model_for(role), "messages": messages}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = tool_choice or "auto"
        if response_format:
            kwargs["response_format"] = response_format
        if temperature is not None:
            kwargs["temperature"] = temperature
        start = time.monotonic()
        try:
            try:
                resp = self._client.chat.completions.create(**kwargs)
            except (APIError, APITimeoutError):
                time.sleep(1.5)
                resp = self._client.chat.completions.create(**kwargs)
        except Exception:
            _record(role, kwargs["model"], None, start, ok=False)
            raise
        _record(role, kwargs["model"], getattr(resp, "usage", None), start, ok=True)
        return to_chat_result(resp)

    def embed(self, text: str) -> list[float]:
        start = time.monotonic()
        try:
            resp = self._client.embeddings.create(model=settings.embedding_model, input=text[:8000])
        except Exception:
            _record("embedding", settings.embedding_model, None, start, ok=False)
            raise
        _record("embedding", settings.embedding_model, getattr(resp, "usage", None), start, ok=True)
        return list(resp.data[0].embedding)


def _record(role: str, model: str, usage_obj: Any, start: float, ok: bool) -> None:
    from app import usage

    try:
        usage.record_model_call(
            role, model,
            getattr(usage_obj, "prompt_tokens", None), getattr(usage_obj, "completion_tokens", None),
            int((time.monotonic() - start) * 1000), ok,
        )
    except Exception:  # usage logging must never break inference
        logger.exception("could not record model call")


_llm: LLM | None = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        if settings.fake_services:
            from app.demo.fakes import demo_llm

            _llm = demo_llm()
        else:
            _llm = TokenFactoryLLM()
    return _llm


def set_llm(llm: LLM | None) -> None:
    global _llm
    _llm = llm


def embed(text: str) -> list[float]:
    """Module-level helper kept for app.memory (v1 interface)."""
    return get_llm().embed(text)


def image_part(data: bytes, mime: str) -> dict:
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(data).decode()}"}}


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def _parse_json_object(text: str | None) -> dict | None:
    if not text:
        return None
    cleaned = _FENCE.sub("", text.strip()).strip()
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    return value if isinstance(value, dict) else None


def structured(messages: list[dict], name: str, schema: dict, *, role: str = "reasoner") -> dict:
    """Get a JSON object matching `schema`: json_schema response_format first,
    then one retry as a forced single tool call (works on models without
    JSON-mode support)."""
    llm = get_llm()
    try:
        result = llm.chat(
            messages, role=role,
            response_format={"type": "json_schema", "json_schema": {"name": name, "schema": schema, "strict": True}},
        )
        parsed = _parse_json_object(result.content)
        if parsed is not None:
            return parsed
    except Exception:
        logger.info("json_schema response_format failed for %s; falling back to forced tool", name)
    tool = {"type": "function", "function": {"name": name, "description": f"Return the {name}.", "parameters": schema}}
    result = llm.chat(messages, role=role, tools=[tool], tool_choice={"type": "function", "function": {"name": name}})
    for tc in result.tool_calls:
        if tc.name == name and not tc.parse_error:
            return tc.arguments
    parsed = _parse_json_object(result.content)
    if parsed is not None:
        return parsed
    raise ValueError(f"model did not return a valid {name}")


def verify_models(available: list[str], required: dict[str, str]) -> list[str]:
    problems = []
    for role, model_id in required.items():
        if not model_id:
            problems.append(f"{role}: no model configured")
        elif model_id not in available:
            close = difflib.get_close_matches(model_id, available, n=3, cutoff=0.3)
            lowered = [a for a in available if a.lower() == model_id.lower()]
            hints = lowered + [c for c in close if c not in lowered]
            hint = f" — did you mean: {', '.join(hints[:3])}" if hints else ""
            problems.append(f"{role}: model '{model_id}' not found on Token Factory{hint}")
    return problems
