"""Thin wrapper around the Nebius Token Factory OpenAI-compatible endpoint.
Isolates the rest of the app from the SDK/model-slug details in one place."""
from __future__ import annotations

import time
from typing import Any

from openai import APIError, APITimeoutError, OpenAI

from app.config import settings

_client = OpenAI(base_url=settings.nebius_base_url, api_key=settings.nebius_api_key)


def chat_completion(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
) -> Any:
    """Returns the raw OpenAI-SDK ChatCompletion response. Retries once on
    transient failure/timeout before letting the error propagate to the
    caller (chat: shown as an inline error; triage: cycle skipped, see
    app/scheduler.py)."""
    kwargs: dict[str, Any] = {"model": settings.nebius_chat_model, "messages": messages}
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"

    try:
        return _client.chat.completions.create(**kwargs)
    except (APIError, APITimeoutError):
        time.sleep(1.5)
        return _client.chat.completions.create(**kwargs)


def embed(text: str) -> list[float]:
    resp = _client.embeddings.create(model=settings.nebius_embedding_model, input=text)
    return resp.data[0].embedding
