"""The pieces every command shares: one incident being changed, the refusal, and the worker's identity.

A command changes the incident and appends its events in one transaction through `Change`. A refusal
is raised as `Refused`, and nothing else changes.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from cha_bagan.adapters.clock import WallClock
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.lifecycle import Trigger, advance
from cha_bagan.core.models import IncidentState

WORKER = ("cha-bagan-ops", "auto_agent")


class Refused(Exception):
    def __init__(self, code: str, detail: str, **data: Any) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.data = data


class Change:
    """One incident being changed: the new JSON and the events, saved together."""

    def __init__(
        self, store: Store, incident_id: str, actor: str, role: str, tx: sqlite3.Connection,
        incident: dict[str, Any] | None = None,
    ) -> None:
        self.store, self.actor, self.role, self.tx = store, actor, role, tx
        self.incident = incident if incident is not None else store.incident(incident_id)
        self.events: list[HistoryEvent] = []

    @property
    def status(self) -> IncidentState:
        return IncidentState(self.incident["status"])

    def event(self, event_type: EventType, note: str, **data: Any) -> None:
        self.events.append(
            HistoryEvent(
                event_type=event_type, entity_type="incident", entity_id=self.incident["id"],
                incident_id=self.incident["id"], actor=self.actor, role=self.role, at=WallClock().now(),
                note=note, data=data,
            )
        )

    def move(self, trigger: Trigger, note: str = "") -> None:
        status, events = advance(
            self.status, trigger, incident_id=self.incident["id"], actor=self.actor, role=self.role,
            at=WallClock().now(), note=note,
        )
        self.incident["status"] = status.value
        self.events.extend(events)

    def save(self) -> None:
        self.incident["version"] += 1
        self.store.update_incident(self.incident, self.tx)
        for item in self.events:
            self.store.append(item, tx=self.tx)


def find_action(incident: dict[str, Any], plan_id: str, action_id: str) -> dict[str, Any] | None:
    plan = incident.get("plan")
    if not plan or plan["id"] != plan_id:
        return None
    return next((a for a in plan["actions"] if a["id"] == action_id), None)
