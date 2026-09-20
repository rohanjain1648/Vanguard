"""Centralized settings, loaded once from environment / .env."""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(
            f"Missing required environment variable: {name}. "
            f"Copy .env.example to .env and fill it in."
        )
    return value


@dataclass(frozen=True)
class Settings:
    nebius_api_key: str
    nebius_base_url: str
    nebius_chat_model: str
    nebius_embedding_model: str

    google_client_id: str
    google_client_secret: str
    google_redirect_uri: str

    fernet_key: str
    app_base_url: str
    db_path: str
    triage_interval_minutes: int
    session_secret: str


def load_settings() -> Settings:
    return Settings(
        nebius_api_key=_require("NEBIUS_API_KEY"),
        nebius_base_url=os.environ.get(
            "NEBIUS_BASE_URL", "https://api.studio.nebius.com/v1/"
        ),
        nebius_chat_model=_require("NEBIUS_CHAT_MODEL"),
        nebius_embedding_model=_require("NEBIUS_EMBEDDING_MODEL"),
        google_client_id=_require("GOOGLE_CLIENT_ID"),
        google_client_secret=_require("GOOGLE_CLIENT_SECRET"),
        google_redirect_uri=os.environ.get(
            "GOOGLE_REDIRECT_URI", "http://localhost:8000/auth/google/callback"
        ),
        fernet_key=_require("FERNET_KEY"),
        app_base_url=os.environ.get("APP_BASE_URL", "http://localhost:8000"),
        db_path=os.environ.get("DB_PATH", "data/app.db"),
        triage_interval_minutes=int(os.environ.get("TRIAGE_INTERVAL_MINUTES", "15")),
        session_secret=os.environ.get("SESSION_SECRET", "change-me"),
    )


settings = load_settings()
