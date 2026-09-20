"""Test env setup. Must set required env vars before anything imports
app.config (which reads them at import time) or app.agent.client (which
constructs an OpenAI client at import time — a dummy key/base URL is fine
since no test hits the network; chat_completion/embed are monkeypatched
per-test wherever they'd otherwise fire a real request)."""
import os

from cryptography.fernet import Fernet

os.environ.setdefault("NEBIUS_API_KEY", "test-key")
os.environ.setdefault("NEBIUS_BASE_URL", "https://example.invalid/v1/")
os.environ.setdefault("NEBIUS_CHAT_MODEL", "test-chat-model")
os.environ.setdefault("NEBIUS_EMBEDDING_MODEL", "test-embedding-model")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-client-id")
os.environ.setdefault("GOOGLE_CLIENT_SECRET", "test-client-secret")
os.environ.setdefault("FERNET_KEY", Fernet.generate_key().decode())
os.environ.setdefault("DB_PATH", "data/test.db")

import pytest  # noqa: E402

from app import db  # noqa: E402
from app.config import settings  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path):
    """Point the DB at a fresh temp file for every test (settings is a
    frozen dataclass, so bypass __setattr__ deliberately here)."""
    object.__setattr__(settings, "db_path", str(tmp_path / "test.db"))
    db.init_db()
    yield
