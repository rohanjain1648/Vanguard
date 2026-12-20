"""Check every Composio tool slug in app/integrations/catalog.py against the
live Composio catalogue, and print each tool's input fields so argument
mappings can be confirmed.  Usage:  python scripts/verify_composio.py"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings  # noqa: E402
from app.integrations import catalog  # noqa: E402


def main() -> int:
    if not settings.composio_api_key:
        print("FAIL: COMPOSIO_API_KEY is not set")
        return 1
    from composio import Composio

    composio = Composio(api_key=settings.composio_api_key)
    bad = 0
    for action in catalog.READ + catalog.WRITE:
        try:
            raw = composio.tools.get_raw_composio_tool_by_slug(action.slug)
            schema = getattr(raw, "input_parameters", None) or {}
            fields = sorted((schema.get("properties") or {}).keys()) if isinstance(schema, dict) else []
            sent = sorted(action.to_composio(_sample(action)).keys())
            unknown = [f for f in sent if fields and f not in fields]
            flag = "OK  " if not unknown else "WARN"
            print(f"{flag} {action.name:24} {action.slug:36} fields={fields}")
            if unknown:
                print(f"       we send fields the tool does not declare: {unknown}")
                bad += 1
        except Exception as exc:  # noqa: BLE001
            print(f"MISS {action.name:24} {action.slug:36} {exc}")
            bad += 1
    print(f"\n{bad} problem(s)")
    return 1 if bad else 0


def _sample(action: catalog.Action) -> dict:
    sample = {"thread_id": "t", "message_id": "m", "attachment_id": "a", "filename": "f.pdf", "repo": "o/r",
              "path": "package.json", "to": ["a@example.com"], "subject": "s", "body": "b", "title": "t",
              "start_iso": "2027-01-05T10:00:00Z", "end_iso": "2027-01-05T10:30:00Z", "event_id": "e",
              "channel": "general", "text": "hi", "team_id": "T"}
    return {k: v for k, v in sample.items() if k in action.params.get("properties", {})}


if __name__ == "__main__":
    raise SystemExit(main())
