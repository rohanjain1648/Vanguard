"""Calendar-related skills. Only talk to CalendarConnector."""
from __future__ import annotations

from datetime import datetime, timedelta

from app.connectors.calendar import CalendarConnector
from app.skills.registry import register

_calendar = CalendarConnector()


def _parse(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


@register(
    name="list_upcoming_events",
    description="List calendar events between two ISO-8601 timestamps.",
    parameters={
        "type": "object",
        "properties": {
            "range_start": {"type": "string", "description": "ISO-8601 datetime"},
            "range_end": {"type": "string", "description": "ISO-8601 datetime"},
        },
        "required": ["range_start", "range_end"],
    },
)
def list_upcoming_events(range_start: str, range_end: str) -> list[dict]:
    return _calendar.list_events(_parse(range_start), _parse(range_end))


@register(
    name="find_free_slot",
    description=(
        "Find open time slots of at least `duration_minutes` within a given "
        "range. The caller should pass a sensibly bounded range (e.g. business "
        "hours of a specific day), since this does not assume any timezone or "
        "working-hours convention on its own."
    ),
    parameters={
        "type": "object",
        "properties": {
            "duration_minutes": {"type": "integer"},
            "range_start": {"type": "string", "description": "ISO-8601 datetime"},
            "range_end": {"type": "string", "description": "ISO-8601 datetime"},
        },
        "required": ["duration_minutes", "range_start", "range_end"],
    },
)
def find_free_slot(duration_minutes: int, range_start: str, range_end: str) -> list[str]:
    start, end = _parse(range_start), _parse(range_end)
    events = _calendar.list_events(start, end)

    busy: list[tuple[datetime, datetime]] = []
    for e in events:
        try:
            busy.append((_parse(e["start"]), _parse(e["end"])))
        except ValueError:
            continue  # skip all-day events (date-only, no time component)
    busy.sort()

    duration = timedelta(minutes=duration_minutes)
    step = timedelta(minutes=15)
    slots: list[str] = []
    cursor = start
    while cursor + duration <= end and len(slots) < 5:
        slot_end = cursor + duration
        overlaps = any(cursor < b_end and slot_end > b_start for b_start, b_end in busy)
        if not overlaps:
            slots.append(cursor.isoformat())
            cursor += duration
        else:
            cursor += step
    return slots


@register(
    name="schedule_event",
    description="Create a calendar event.",
    parameters={
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "start": {"type": "string", "description": "ISO-8601 datetime"},
            "end": {"type": "string", "description": "ISO-8601 datetime"},
            "attendees": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["title", "start", "end"],
    },
)
def schedule_event(title: str, start: str, end: str, attendees: list[str] | None = None) -> dict:
    event_id = _calendar.create_event(title, _parse(start), _parse(end), attendees)
    return {"event_id": event_id, "status": "scheduled"}
