"""The reasoning core, shared by chat and background sweeps.

The loop is only ever given `read` and `propose` skills (see registry). It
cannot change a connected app; approved writes happen in the executor."""
from __future__ import annotations

import json
from contextvars import ContextVar
from typing import Any

from app.agent.client import get_llm
from app.agent.prompts import CHAT_SYSTEM, TRIAGE_SYSTEM
from app.memory import add_message, get_recent_messages, search_memory
from app.skills.registry import execute, tool_specs

MAX_ITERATIONS = 8
current_source: ContextVar[str] = ContextVar("current_source", default="chat")
current_actor: ContextVar[str] = ContextVar("current_actor", default="owner")


def run_chat(session_id: str, user_input: str, *, actor: str = "owner") -> str:
    add_message(session_id, "user", user_input)
    try:
        facts = search_memory(user_input, k=5)
    except Exception:  # memory recall is best-effort
        facts = []
    system = CHAT_SYSTEM + _facts_block(facts)
    history = get_recent_messages(session_id, limit=10)
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
    messages += [{"role": h["role"], "content": h["content"]} for h in history]
    src, act = current_source.set("chat"), current_actor.set(actor)
    try:
        reply = _run_loop(messages)
    finally:
        current_source.reset(src)
        current_actor.reset(act)
    add_message(session_id, "assistant", reply)
    return reply


def run_triage(items: list[dict[str, Any]], *, source: str) -> str:
    """One sweep pass over a batch of new items. Proposals are persisted as a
    side effect of the model calling `propose_action`; the text is a summary."""
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": TRIAGE_SYSTEM},
        {"role": "user", "content": f"New {source} items:\n{json.dumps(items, indent=2, default=str)}"},
    ]
    token = current_source.set(source)
    try:
        return _run_loop(messages)
    finally:
        current_source.reset(token)


def _facts_block(facts: list[dict[str, Any]]) -> str:
    if not facts:
        return ""
    return "\n\nKnown facts about the founder:\n" + "\n".join(f"- {f['text']}" for f in facts)


def _run_loop(messages: list[dict[str, Any]]) -> str:
    llm = get_llm()
    tools = tool_specs({"read", "propose"})
    for _ in range(MAX_ITERATIONS):
        result = llm.chat(messages, tools=tools)
        if not result.tool_calls:
            return result.content or ""
        messages.append(result.assistant_message())
        for call in result.tool_calls:
            if call.parse_error:
                content = json.dumps({"error": f"{call.parse_error}. Call {call.name} again with a valid JSON object."})
            else:
                content = execute(call.name, call.arguments)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
    return "I wasn't able to finish that within the allotted steps — could you rephrase or simplify the request?"
