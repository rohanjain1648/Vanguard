import json
from datetime import datetime, timedelta

import app.skills  # noqa: F401 - import registers every skill
from app.db import get_conn
from app.skills import calendar_skills
from app.skills.registry import execute, tool_specs


def test_all_expected_skills_are_registered():
    names = {spec["function"]["name"] for spec in tool_specs()}
    assert {
        "list_new_emails",
        "summarize_thread",
        "draft_reply",
        "list_upcoming_events",
        "find_free_slot",
        "schedule_event",
        "create_task",
        "remember_fact",
        "search_memory",
        "flag_item",
    }.issubset(names)


def test_create_task_skill_persists_a_row():
    result = json.loads(execute("create_task", {"text": "Buy milk"}))
    assert result["status"] == "created"

    with get_conn() as conn:
        row = conn.execute(
            "SELECT text FROM tasks WHERE id = ?", (result["id"],)
        ).fetchone()
    assert row["text"] == "Buy milk"


def test_execute_unknown_skill_returns_error_not_an_exception():
    result = json.loads(execute("does_not_exist", {}))
    assert "error" in result


def test_execute_catches_exceptions_from_skill_function():
    # create_task requires `text` — calling with no args should be caught
    # and surfaced to the model, not raised.
    result = json.loads(execute("create_task", {}))
    assert "error" in result


def test_find_free_slot_skips_busy_ranges(monkeypatch):
    range_start = datetime(2026, 9, 1, 9, 0)
    range_end = datetime(2026, 9, 1, 12, 0)
    busy_end = range_start + timedelta(minutes=30)

    def fake_list_events(_start, _end):
        return [
            {
                "id": "evt-1",
                "title": "Standup",
                "start": range_start.isoformat(),
                "end": busy_end.isoformat(),
                "attendees": [],
            }
        ]

    monkeypatch.setattr(calendar_skills._calendar, "list_events", fake_list_events)

    slots = calendar_skills.find_free_slot(
        duration_minutes=30,
        range_start=range_start.isoformat(),
        range_end=range_end.isoformat(),
    )

    assert slots
    first_slot = datetime.fromisoformat(slots[0])
    assert first_slot >= busy_end
