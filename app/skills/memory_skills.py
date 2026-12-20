"""Memory skills. The model decides what's worth remembering — this is
never a blind log of everything, only explicit `remember_fact` calls."""
from __future__ import annotations

from app import memory
from app.skills.registry import register


@register(
    name="remember_fact",
    description=(
        "Persist a durable fact or preference about the user for future "
        "sessions (e.g. 'no meetings before 10am', 'always CC Priya on "
        "client threads'). Only call this for things worth remembering "
        "long-term, not routine conversation."
    ),
    parameters={
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    },
)
def remember_fact(text: str) -> dict:
    from app.agent.loop import current_actor

    if current_actor.get() != "owner":
        return {"status": "not saved", "reason": "demo mode: memory is read-only for judges"}
    fact_id = memory.remember_fact(text, source="chat")
    return {"id": fact_id, "status": "remembered"}


@register(
    name="search_memory",
    description="Recall previously remembered facts relevant to a query.",
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "k": {"type": "integer", "description": "Max results. Defaults to 5."},
        },
        "required": ["query"],
    },
)
def search_memory(query: str, k: int = 5) -> list[dict]:
    return memory.search_memory(query, k=k)
