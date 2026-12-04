"""Ask the author, and reply to a notification (signature move 8). The notifier writes the rows itself.

Asking the author records an author_asked event with the drafted message. The notifier turns it into a
notification for that person. Their reply records author_replied on the incident, which the notifier
turns into a notification for the on-call person. A reply to any other notification is an acknowledgement.
"""

from __future__ import annotations

from typing import Any

from cha_bagan.adapters.clock import WallClock
from cha_bagan.adapters.notifier import set_reply
from cha_bagan.adapters.reasoning.texts import ask_author_draft
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.models import IncidentDetail

from .commands import Refused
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
        [item] = [n for n in _for_event(store, tx, event.seq)]
    return item


def reply(store: Store, notification_id: str, text: str, actor: str, role: str) -> dict[str, Any]:
    now = WallClock().now()
    with store.transaction() as tx:
        item = store.notification(notification_id, tx)
        if item is None:
            raise Refused("NOT_FOUND", notification_id)
        if item["reply"] is not None:
            raise Refused("ALREADY_REPLIED", f"{item['id']} was answered by {item['reply']['actor']}")
        set_reply(tx, item["seq"], text, actor, role, now)
        if item["kind"] == "ask_author":
            store.append(
                HistoryEvent(
                    event_type=EventType.AUTHOR_REPLIED, entity_type="incident", entity_id=item["incident_id"],
                    incident_id=item["incident_id"], actor=actor, role=role, at=now, note=text,
                    data={"notification": item["id"]},
                ),
                tx=tx,
            )
    found = store.notification(notification_id)
    assert found is not None
    return found


def _for_event(store: Store, tx: Any, event_seq: int | None) -> list[dict[str, Any]]:
    row = tx.execute("SELECT seq FROM notifications WHERE event_seq = ?", (event_seq,)).fetchone()
    return [store.notification(f"NTF-{row[0]}", tx)] if row else []
