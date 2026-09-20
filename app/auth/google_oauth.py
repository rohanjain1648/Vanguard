"""Google OAuth2 flow for a single test user. Tokens are encrypted at rest
in the `credentials` table (see app/auth/crypto.py) and transparently
refreshed on load."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

from app.auth.crypto import decrypt, encrypt
from app.config import settings
from app.db import get_conn

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events",
]


def _client_config() -> dict:
    return {
        "web": {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [settings.google_redirect_uri],
        }
    }


def build_flow() -> Flow:
    flow = Flow.from_client_config(_client_config(), scopes=SCOPES)
    flow.redirect_uri = settings.google_redirect_uri
    return flow


def get_authorization_url() -> str:
    flow = build_flow()
    auth_url, _state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",  # force refresh_token issuance even on re-auth
    )
    return auth_url


def exchange_code(authorization_response_url: str) -> None:
    flow = build_flow()
    flow.fetch_token(authorization_response=authorization_response_url)
    save_credentials(flow.credentials)


def save_credentials(creds: Credentials) -> None:
    payload = encrypt(creds.to_json())
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO credentials (id, encrypted_token, updated_at)
            VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET encrypted_token = excluded.encrypted_token,
                                           updated_at = excluded.updated_at
            """,
            (payload, now),
        )


def has_credentials() -> bool:
    with get_conn() as conn:
        row = conn.execute("SELECT 1 FROM credentials WHERE id = 1").fetchone()
    return row is not None


def get_credentials() -> Credentials:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT encrypted_token FROM credentials WHERE id = 1"
        ).fetchone()
    if row is None:
        raise RuntimeError("Not connected to Google yet — visit /auth/google/login")

    info = json.loads(decrypt(row["encrypted_token"]))
    creds = Credentials.from_authorized_user_info(info, SCOPES)

    if creds.expired and creds.refresh_token:
        creds.refresh(GoogleAuthRequest())
        save_credentials(creds)

    return creds
