"""Gmail connector. All Gmail API access lives here — skills never touch
googleapiclient directly."""
from __future__ import annotations

import base64
from datetime import datetime
from email.mime.text import MIMEText
from typing import Any

from googleapiclient.discovery import build

from app.auth.google_oauth import get_credentials
from app.connectors.base import Connector


def _service():
    return build("gmail", "v1", credentials=get_credentials(), cache_discovery=False)


def _header(headers: list[dict], name: str) -> str:
    for h in headers:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


class GmailConnector(Connector):
    def list_new_messages(self, since: datetime) -> list[dict[str, Any]]:
        svc = _service()
        after_ts = int(since.timestamp())
        resp = (
            svc.users()
            .messages()
            .list(userId="me", q=f"after:{after_ts}", maxResults=25)
            .execute()
        )
        messages = []
        for m in resp.get("messages", []):
            full = (
                svc.users()
                .messages()
                .get(userId="me", id=m["id"], format="metadata",
                     metadataHeaders=["Subject", "From", "Date"])
                .execute()
            )
            headers = full.get("payload", {}).get("headers", [])
            messages.append(
                {
                    "id": full["id"],
                    "thread_id": full["threadId"],
                    "subject": _header(headers, "Subject"),
                    "from": _header(headers, "From"),
                    "snippet": full.get("snippet", ""),
                }
            )
        return messages

    def get_thread_text(self, thread_id: str) -> str:
        svc = _service()
        thread = svc.users().threads().get(userId="me", id=thread_id, format="metadata",
                                            metadataHeaders=["Subject", "From"]).execute()
        parts = []
        for msg in thread.get("messages", []):
            headers = msg.get("payload", {}).get("headers", [])
            parts.append(
                f"From: {_header(headers, 'From')}\n"
                f"Subject: {_header(headers, 'Subject')}\n"
                f"{msg.get('snippet', '')}"
            )
        return "\n---\n".join(parts)

    def create_draft(self, thread_id: str, body: str) -> str:
        svc = _service()
        thread = svc.users().threads().get(userId="me", id=thread_id, format="metadata",
                                            metadataHeaders=["Subject", "From", "Message-ID"]).execute()
        last_msg = thread["messages"][-1]
        headers = last_msg.get("payload", {}).get("headers", [])
        to_addr = _header(headers, "From")
        subject = _header(headers, "Subject")
        if subject and not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"

        mime = MIMEText(body)
        mime["to"] = to_addr
        mime["subject"] = subject
        raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()

        draft = (
            svc.users()
            .drafts()
            .create(userId="me", body={"message": {"raw": raw, "threadId": thread_id}})
            .execute()
        )
        return draft["id"]

    def list_new_since(self, since: datetime) -> list[dict[str, Any]]:
        return [
            {
                "id": m["id"],
                "type": "email",
                "summary": f"Email from {m['from']}: {m['subject']} — {m['snippet']}",
                "thread_id": m["thread_id"],
            }
            for m in self.list_new_messages(since)
        ]
