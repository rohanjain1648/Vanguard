"""Skills are plain Python functions + a JSON schema, registered here.

Two kinds, and only two:
  read     — looks things up (apps, web, memory, attachments); safe to run in the loop
  propose  — records a proposal for the founder to approve; changes nothing
There is deliberately no "write" kind: writes to connected apps happen only in
app/proposals/executor.py, after the founder approves."""
from __future__ import annotations

import json
from typing import Any, Callable, Literal

Kind = Literal["read", "propose"]
_REGISTRY: dict[str, dict[str, Any]] = {}


def register(name: str, description: str, parameters: dict[str, Any], kind: Kind = "read") -> Callable:
    if kind not in ("read", "propose"):
        raise ValueError(f"skill kind must be 'read' or 'propose', got {kind!r}")

    def decorator(fn: Callable) -> Callable:
        _REGISTRY[name] = {
            "function": fn,
            "kind": kind,
            "schema": {"type": "function", "function": {"name": name, "description": description, "parameters": parameters}},
        }
        return fn

    return decorator


def tool_specs(kinds: set[str] | frozenset[str] = frozenset({"read", "propose"})) -> list[dict[str, Any]]:
    return [e["schema"] for e in _REGISTRY.values() if e["kind"] in kinds]


def registered() -> dict[str, str]:
    """name -> kind, for introspection and tests."""
    return {name: e["kind"] for name, e in _REGISTRY.items()}


def execute(name: str, arguments: dict[str, Any]) -> str:
    if name not in _REGISTRY:
        return json.dumps({"error": f"Unknown skill: {name}"})
    try:
        result = _REGISTRY[name]["function"](**arguments)
        return result if isinstance(result, str) else json.dumps(result, default=str)
    except TypeError as exc:
        return json.dumps({"error": f"bad arguments for {name}: {exc}"})
    except Exception as exc:  # noqa: BLE001 - surfaced to the model, not swallowed
        return json.dumps({"error": str(exc)})
