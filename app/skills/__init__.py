"""Importing this package registers every skill (each module's `register`
decorator runs on import)."""
from app.skills import (  # noqa: F401
    calendar_skills,
    email_skills,
    memory_skills,
    task_skills,
    triage_skills,
)
