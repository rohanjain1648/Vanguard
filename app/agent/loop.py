"""The reasoning core, shared by chat and triage. Two thin entry points
(`run_chat`, `run_triage`) build different prompts/messages and hand off to
the same tool-calling loop."""
from __future__ import annotations

import json
from typing import Any

from app.agent.client import chat_completion
from app.agent.prompts import CHAT_SYSTEM_PROMPT, TRIAGE_SYSTEM_PROMPT
from app.memory import add_message, get_recent_messages, search_memory
from app.skills.registry import execute, tool_specs

MAX_ITERATIONS = 6


def run_chat(session_id: str, user_input: str) -> str:
    add_message(session_id, "user", user_input)

    relevant_facts = search_memory(user_input, k=5)
    system = CHAT_SYSTEM_PROMPT + _facts_block(relevant_facts)

    history = get_recent_messages(session_id, limit=10)
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
    messages += [{"role": h["role"], "content": h["content"]} for h in history]

    reply = _run_loop(messages)
    add_message(session_id, "assistant", reply)
    return reply


def run_triage(context_items: list[dict[str, Any]]) -> str:
    """Runs one triage pass over a batch of new items. Actionable items are
    persisted as a side effect of the model calling `flag_item` during the
    loop — the returned text is only a human-readable summary, not parsed."""
    items_block = json.dumps(context_items, indent=2)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": TRIAGE_SYSTEM_PROMPT},
        {"role": "user", "content": f"New items this cycle:\n{items_block}"},
    ]
    return _run_loop(messages)


def _facts_block(facts: list[dict[str, Any]]) -> str:
    if not facts:
        return ""
    lines = "\n".join(f"- {f['text']}" for f in facts)
    return f"\n\nRelevant known facts about the user:\n{lines}"


def _run_loop(messages: list[dict[str, Any]]) -> str:
    tools = tool_specs()
    for _ in range(MAX_ITERATIONS):
        response = chat_completion(messages, tools=tools)
        choice = response.choices[0].message

        if not choice.tool_calls:
            return choice.content or ""

        messages.append(
            {
                "role": "assistant",
                "content": choice.content or "",
                "tool_calls": [tc.model_dump() for tc in choice.tool_calls],
            }
        )
        for tool_call in choice.tool_calls:
            args = json.loads(tool_call.function.arguments or "{}")
            result = execute(tool_call.function.name, args)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": result,
                }
            )

    return (
        "I wasn't able to finish that within the allotted steps — "
        "could you rephrase or simplify the request?"
    )
