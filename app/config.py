"""Centralized settings, loaded once from environment / .env.

Nothing here raises at import: a missing key is reported by
`settings.missing()` (shown as a banner in the UI and by
scripts/smoke_live.py) so the app can still boot in fake-services mode."""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

REQUIRED_FOR_LIVE = (
    "NEBIUS_API_KEY",
    "NEBIUS_REASONER_MODEL",
    "NEBIUS_EMBEDDING_MODEL",
    "COMPOSIO_API_KEY",
    "TAVILY_API_KEY",
    "OWNER_PASSWORD",
)


def _csv(name: str) -> tuple[str, ...]:
    raw = os.environ.get(name, "")
    return tuple(p.strip() for p in raw.split(",") if p.strip())


def _opt(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    nebius_api_key: str
    nebius_base_url: str
    reasoner_model: str
    embedding_model: str
    voice_base_model: str
    voice_endpoint_model: str | None
    voice_eval_base_url: str | None

    composio_api_key: str
    founder_user_id: str
    founder_email: str | None
    demo_sender_user_id: str
    tavily_api_key: str

    app_base_url: str
    db_path: str
    session_secret: str
    owner_password: str
    judge_password: str | None
    send_allowlist: tuple[str, ...]
    judge_chat_per_hour: int

    triage_interval_minutes: int
    world_sweep_hours: int
    world_relevance_threshold: float
    tavily_daily_credit_cap: int
    github_watch_repos: tuple[str, ...]
    voice_dataset: str
    enable_scheduler: bool
    fake_services: bool

    def missing(self) -> list[str]:
        return [name for name in REQUIRED_FOR_LIVE if not os.environ.get(name, "").strip()]


WEAK_SECRETS = {"", "change-me", "change-me-to-a-long-random-string", "dev", "secret"}


def check_session_secret(s: "Settings") -> None:
    """Refuse to serve real data behind a guessable cookie-signing key."""
    if s.fake_services:
        return
    if s.session_secret in WEAK_SECRETS or len(s.session_secret) < 32:
        raise RuntimeError("SESSION_SECRET is missing or weak: set it to a random string of 32+ characters "
                           "(e.g. python -c \"import secrets; print(secrets.token_urlsafe(48))\")")


def load_settings() -> Settings:
    env = os.environ.get
    return Settings(
        nebius_api_key=env("NEBIUS_API_KEY", ""),
        nebius_base_url=env("NEBIUS_BASE_URL", "https://api.tokenfactory.nebius.com/v1/"),
        reasoner_model=env("NEBIUS_REASONER_MODEL", ""),
        embedding_model=env("NEBIUS_EMBEDDING_MODEL", ""),
        voice_base_model=env("NEBIUS_VOICE_BASE_MODEL", "Qwen/Qwen3-8B"),
        voice_endpoint_model=_opt("NEBIUS_VOICE_ENDPOINT_MODEL"),
        voice_eval_base_url=_opt("VOICE_EVAL_BASE_URL"),
        composio_api_key=env("COMPOSIO_API_KEY", ""),
        founder_user_id=env("FOUNDER_USER_ID", "founder"),
        founder_email=(_opt("FOUNDER_EMAIL") or "").lower() or None,
        demo_sender_user_id=env("DEMO_SENDER_USER_ID", "demo-sender"),
        tavily_api_key=env("TAVILY_API_KEY", ""),
        app_base_url=env("APP_BASE_URL", "http://localhost:8000"),
        db_path=env("DB_PATH", "data/fake.db" if _flag("CHIEF_FAKE_SERVICES", False) else "data/app.db"),
        session_secret=env("SESSION_SECRET", "change-me"),
        owner_password=env("OWNER_PASSWORD", ""),
        judge_password=_opt("JUDGE_PASSWORD"),
        send_allowlist=tuple(a.lower() for a in _csv("SEND_ALLOWLIST")),
        judge_chat_per_hour=int(env("JUDGE_CHAT_PER_HOUR", "20")),
        triage_interval_minutes=int(env("TRIAGE_INTERVAL_MINUTES", "15")),
        world_sweep_hours=int(env("WORLD_SWEEP_HOURS", "3")),
        world_relevance_threshold=float(env("WORLD_RELEVANCE_THRESHOLD", "0.7")),
        tavily_daily_credit_cap=int(env("TAVILY_DAILY_CREDIT_CAP", "40")),
        github_watch_repos=_csv("GITHUB_WATCH_REPOS"),
        voice_dataset=env("VOICE_DATASET", "rohan"),
        enable_scheduler=_flag("ENABLE_SCHEDULER", True),
        fake_services=_flag("CHIEF_FAKE_SERVICES", False),
    )


settings = load_settings()
