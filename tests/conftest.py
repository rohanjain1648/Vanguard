"""Test env setup. Env vars must be set before anything imports app.config.
No test touches the network: the three external gateways (Token Factory,
Composio, Tavily) are replaced by fakes from tests/fakes.py."""
import os

os.environ.update(
    {
        "NEBIUS_API_KEY": "test-key",
        "NEBIUS_BASE_URL": "https://example.invalid/v1/",
        "NEBIUS_REASONER_MODEL": "nvidia/test-reasoner-vl",
        "NEBIUS_EMBEDDING_MODEL": "test-embedding-model",
        "COMPOSIO_API_KEY": "test-composio",
        "TAVILY_API_KEY": "tvly-test",
        "OWNER_PASSWORD": "owner-pw",
        "JUDGE_PASSWORD": "judge-pw",
        "SEND_ALLOWLIST": "judge-inbox@example.com",
        "ENABLE_SCHEDULER": "0",
        "DB_PATH": "data/test.db",
        "SESSION_SECRET": "test-session-secret-0123456789abcdef-long-enough",
    }
)
for _k in ("NEBIUS_VOICE_ENDPOINT_MODEL", "VOICE_EVAL_BASE_URL", "CHIEF_FAKE_SERVICES"):
    os.environ.pop(_k, None)

import pytest  # noqa: E402

from app import db  # noqa: E402
from app.config import settings  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path):
    """Fresh temp DB per test (settings is frozen, so bypass __setattr__)."""
    object.__setattr__(settings, "db_path", str(tmp_path / "test.db"))
    db.init_db()
    yield
