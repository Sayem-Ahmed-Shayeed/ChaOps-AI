"""History event types and a small event bus (PLAN.md section 6.8). Owner: Araf.

The events table is append-only. Nothing is ever updated or deleted. State tables are
projections of these events, written in the same transaction.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime
from enum import StrEnum
from typing import Any


class EventType(StrEnum):
    # Required by the statement (section 9)
    INCIDENT_DETECTED = "incident_detected"
    INDICATOR_COMPUTED = "indicator_computed"
    CAUSE_ATTRIBUTED = "cause_attributed"
    CAUSE_DECLINED = "cause_declined"
    SEVERITY_CHANGED = "severity_changed"
    PLAN_PROPOSED = "plan_proposed"
    APPROVAL_REQUESTED = "approval_requested"
    ACTION_EXECUTED = "action_executed"
    ACTION_REPLAYED = "action_replayed"
    ACTION_REFUSED = "action_refused"
    RECOVERY_VERIFIED = "recovery_verified"
    INCIDENT_RESOLVED = "incident_resolved"
    INCIDENT_ESCALATED = "incident_escalated"
    # Our own
    STATUS_CHANGED = "status_changed"
    ATTRIBUTION_CONFIRMED = "attribution_confirmed"
    ATTRIBUTION_CORRECTED = "attribution_corrected"
    PLAN_EDITED = "plan_edited"
    APPROVAL_GRANTED = "approval_granted"
    APPROVAL_REJECTED = "approval_rejected"
    APPROVAL_TIMED_OUT = "approval_timed_out"
    VERIFICATION_FAILED = "verification_failed"
    INCIDENT_REOPENED = "incident_reopened"
    RECURRENCE_LINKED = "recurrence_linked"
    CLOSURE_REFUSED = "closure_refused"
    INJECTION_FLAGGED = "injection_flagged"
    GUARDRAIL_REJECTED = "guardrail_rejected"
    AI_UNAVAILABLE = "ai_unavailable"
    AGENT_STEP = "agent_step"
    TAKEOVER = "takeover"
    AUTONOMY_CHANGED = "autonomy_changed"
    KILL_SWITCH_CHANGED = "kill_switch_changed"
    CONFIG_CHANGED = "config_changed"
    CONTROLLER_CONFLICT_DETECTED = "controller_conflict_detected"
    AUTHOR_ASKED = "author_asked"
    AUTHOR_REPLIED = "author_replied"
    WATCH_ALERT = "watch_alert"  # the watcher saw a service page, or a webhook alert fired or resolved


@dataclass
class HistoryEvent:
    event_type: EventType
    entity_type: str  # "incident", "action", "plan", "run", "config" ...
    entity_id: str
    actor: str
    role: str
    at: datetime  # wall clock
    note: str = ""
    incident_id: str | None = None
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    data: dict[str, Any] = dfield(default_factory=dict)
    seq: int | None = None  # assigned by the audit store when the event is appended


Handler = Callable[[HistoryEvent], None]


class EventBus:
    """Observer for domain events. Handlers run in the order they subscribed."""

    def __init__(self) -> None:
        self._handlers: dict[EventType | None, list[Handler]] = defaultdict(list)

    def subscribe(self, handler: Handler, event_type: EventType | None = None) -> None:
        """Subscribe to one event type, or to every event when event_type is None."""
        self._handlers[event_type].append(handler)

    def publish(self, event: HistoryEvent) -> None:
        for handler in (*self._handlers[None], *self._handlers[event.event_type]):
            handler(event)
