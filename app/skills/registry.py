"""Skills are plain Python functions + a JSON schema, registered here.
Adding a skill is: write the function, add its schema, call `register`.
No agent framework — the agent loop just needs `tool_specs()` (OpenAI
tool-calling format) and `execute(name, arguments)`."""
from __future__ import annotations

import json
from typing import Any, Callable

_REGISTRY: dict[str, dict[str, Any]] = {}


def register(name: str, description: str, parameters: dict[str, Any]) -> Callable:
    def decorator(fn: Callable) -> Callable:
        _REGISTRY[name] = {
            "function": fn,
            "schema": {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": parameters,
                },
            },
        }
        return fn

    return decorator


def tool_specs() -> list[dict[str, Any]]:
    return [entry["schema"] for entry in _REGISTRY.values()]


def execute(name: str, arguments: dict[str, Any]) -> str:
    if name not in _REGISTRY:
        return json.dumps({"error": f"Unknown skill: {name}"})
    try:
        result = _REGISTRY[name]["function"](**arguments)
        return json.dumps(result) if not isinstance(result, str) else result
    except Exception as exc:  # noqa: BLE001 - surfaced to the model, not swallowed silently
        return json.dumps({"error": str(exc)})
