"""Connectors are the only code that talks to an external service. Each
connector exposes a typed interface for skills to call, plus the common
`list_new_since` used by the background scheduler to detect new items
without needing to know the service's specifics.

Swapping in a mock/offline connector for tests or a demo fallback means
implementing this same interface — nothing above this layer (skills, the
agent loop, the scheduler) needs to change.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any


class Connector(ABC):
    @abstractmethod
    def list_new_since(self, since: datetime) -> list[dict[str, Any]]:
        """Generic new items for triage scanning: [{id, type, summary}, ...]."""
        raise NotImplementedError
