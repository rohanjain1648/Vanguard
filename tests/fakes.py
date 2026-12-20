"""Test doubles for the three external gateways. They live in app/demo/fakes.py
because the app's CHIEF_FAKE_SERVICES mode uses them at runtime too."""
from app.demo.fakes import FakeApps, FakeLLM, FakeWeb  # noqa: F401
