"""Google Calendar connector. All Calendar API access lives here."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from googleapiclient.discovery import build

from app.auth.google_oauth import get_credentials
from app.connectors.base import Connector


def _service():
    return build("calendar", "v3", credentials=get_credentials(), cache_discovery=False)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


class CalendarConnector(Connector):
    def list_events(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        svc = _service()
        resp = (
            svc.events()
            .list(
                calendarId="primary",
                timeMin=_iso(start),
                timeMax=_iso(end),
                singleEvents=True,
                orderBy="startTime",
                maxResults=50,
            )
            .execute()
        )
        events = []
        for e in resp.get("items", []):
            events.append(
                {
                    "id": e["id"],
                    "title": e.get("summary", "(no title)"),
                    "start": e.get("start", {}).get("dateTime", e.get("start", {}).get("date")),
                    "end": e.get("end", {}).get("dateTime", e.get("end", {}).get("date")),
                    "attendees": [a.get("email") for a in e.get("attendees", [])],
                }
            )
        return events

    def create_event(
        self, title: str, start: datetime, end: datetime, attendees: list[str] | None = None
    ) -> str:
        svc = _service()
        body = {
            "summary": title,
            "start": {"dateTime": _iso(start)},
            "end": {"dateTime": _iso(end)},
        }
        if attendees:
            body["attendees"] = [{"email": a} for a in attendees]
        event = svc.events().insert(calendarId="primary", body=body).execute()
        return event["id"]

    def list_new_since(self, since: datetime) -> list[dict[str, Any]]:
        svc = _service()
        # Widen the forward window generously; `updatedMin` (not timeMin)
        # is what actually captures "new/changed since last check".
        resp = (
            svc.events()
            .list(
                calendarId="primary",
                updatedMin=_iso(since),
                timeMin=_iso(since),
                timeMax=_iso(since + timedelta(days=14)),
                singleEvents=True,
                showDeleted=False,
                maxResults=50,
            )
            .execute()
        )
        items = []
        for e in resp.get("items", []):
            start = e.get("start", {}).get("dateTime", e.get("start", {}).get("date"))
            items.append(
                {
                    "id": e["id"],
                    "type": "calendar",
                    "summary": f"Event: {e.get('summary', '(no title)')} at {start}",
                }
            )
        return items
