"""Ask the author, and reply to a notification (signature move 8). The notifier writes the rows itself.

Asking the author records an author_asked event with the drafted message. The notifier turns it into a
notification for that person. Their reply records author_replied on the incident, which the notifier
turns into a notification for the on-call person. A reply to any other notification is an acknowledgement.
"""

from __future__ import annotations

from typing import Any

from cha_bagan.adapters.clock import WallClock
from cha_bagan.adapters.notifier import notification_for_event, set_reply
from cha_bagan.adapters.reasoning.texts import ask_author_draft
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.models import IncidentDetail

from .change import Refused
from .decode import from_json


def ask_author(store: Store, incident_id: str, message: str, lang: str, actor: str, role: str) -> dict[str, Any]:
    stored = store.incident(incident_id)
    if stored is None:
        raise Refused("NOT_FOUND", incident_id)
    draft = ask_author_draft(from_json(IncidentDetail, stored), lang)
    if draft is None:
        raise Refused("NO_AUTHOR", "the cause has no person to ask: it is unknown, or a bot, a service account or ours")
    body = draft["body"] + (f"\n\n{message.strip()}" if message.strip() else "")
    with store.transaction() as tx:
        event = store.append(
            HistoryEvent(
                event_type=EventType.AUTHOR_ASKED, entity_type="incident", entity_id=incident_id,
                incident_id=incident_id, actor=actor, role=role, at=WallClock().now(),
                note=f"asked {draft['to']} about the change", data={**draft, "body": body},
            ),
            tx=tx,
        )
        item = notification_for_event(tx, event.seq)
    assert item is not None, "the notifier writes one for every author_asked event"
    return item


def reply(store: Store, notification_id: str, text: str, actor: str, role: str) -> dict[str, Any]:
    now = WallClock().now()
    with store.transaction() as tx:
        item = store.notification(notification_id, tx)
        if item is None:
            raise Refused("NOT_FOUND", notification_id)
        if item["reply"] is not None:
            raise Refused("ALREADY_REPLIED", f"{item['id']} was answered by {item['reply']['actor']}")
        answered = item | {"reply": set_reply(tx, item["seq"], text, actor, role, now)}
        if item["kind"] == "ask_author":
            store.append(
                HistoryEvent(
                    event_type=EventType.AUTHOR_REPLIED, entity_type="incident", entity_id=item["incident_id"],
                    incident_id=item["incident_id"], actor=actor, role=role, at=now, note=text,
                    data={"notification": item["id"]},
                ),
                tx=tx,
            )
    return answered


# The incident status each kind of message waits for. Questions to the author wait for their answer instead.
_WAITS_FOR = {"approval": "AWAITING_APPROVAL", "review": "NEEDS_REVIEW", "escalated": "ESCALATED"}


def with_state(store: Store, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each message with `settled` and `waiting`, so every client counts the same messages.

    `settled`: why it no longer needs anyone, or None while it still does. A message whose incident has moved
    past what it asked for (approved, reviewed, no longer escalated) is settled.
    `waiting`: it still needs a person. An approval, review or escalation waits until it is settled, and an
    acknowledgement does not end that. A question to the author waits for the answer. An answer never waits."""
    status: dict[str, str | None] = {}
    out = []
    for item in items:
        settled = None
        waits = _WAITS_FOR.get(item["kind"])
        if waits:
            incident_id = item["incident_id"]
            if incident_id not in status:
                stored = store.incident(incident_id)
                status[incident_id] = stored["status"] if stored else None
            now = status[incident_id]
            if now is not None and now != waits:
                settled = f"No longer waiting: {incident_id} is now {now.replace('_', ' ').lower()}."
            waiting = settled is None
        else:
            waiting = item["kind"] == "ask_author" and not item.get("reply")
        out.append(item | {"settled": settled, "waiting": waiting})
    return out
