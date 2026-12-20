"""The only skills that lead to app changes — and they change nothing: they
record proposals for the founder to approve (see app/proposals/executor.py)."""
from __future__ import annotations

import json

from app.agent import loop
from app.integrations import catalog
from app.proposals import store
from app.skills.registry import register

_ACTIONS = list(catalog.WRITE_ACTIONS)


@register(
    name="propose_action",
    kind="propose",
    description=(
        "Propose ONE change to a connected app for the founder to approve. Nothing happens until they approve. "
        "Actions and their arguments: "
        + "; ".join(f"{a.name} {json.dumps(a.params['properties'])}" for a in catalog.WRITE)
        + ". For email and Slack, put the message in draft_text (it is rewritten in the founder's voice) "
        "and the message you are replying to in context_text."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": _ACTIONS},
            "title": {"type": "string", "description": "Short headline the founder sees."},
            "why": {"type": "string", "description": "One or two sentences: why this matters now."},
            "arguments": {"type": "object"},
            "citations": {"type": "array", "items": {"type": "object", "properties": {
                "label": {"type": "string"}, "url": {"type": "string"}}}},
            "draft_text": {"type": "string"},
            "context_text": {"type": "string"},
        },
        "required": ["action", "title", "why", "arguments"],
    },
)
def propose_action(action: str, title: str, why: str, arguments, citations: list | None = None,
                   draft_text: str | None = None, context_text: str | None = None) -> dict:
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return {"error": "arguments must be a JSON object"}
    try:
        pid = store.create(source=loop.current_source.get(), kind="action", title=title, why=why,
                           citations=citations or [], action=action, arguments=arguments,
                           draft_text=draft_text, context_text=context_text)
    except ValueError as exc:
        return {"error": f"proposal rejected: {exc}"}
    return {"proposal_id": pid, "status": "waiting for the founder's approval"}


@register(
    name="propose_brief",
    kind="propose",
    description="Put a short briefing on the founder's dashboard (no app change). Use for useful context that needs no action.",
    parameters={
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "body_markdown": {"type": "string"},
            "citations": {"type": "array", "items": {"type": "object"}},
        },
        "required": ["title", "body_markdown"],
    },
)
def propose_brief(title: str, body_markdown: str, citations: list | None = None) -> dict:
    pid = store.create(source=loop.current_source.get(), kind="brief", title=title, why=body_markdown,
                       citations=citations or [], action=None, arguments=None, draft_text=None, context_text=None)
    return {"proposal_id": pid}
