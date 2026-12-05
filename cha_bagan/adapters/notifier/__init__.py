"""Notifications for a person: the on-call phone polls them, the web shows them (signature move 8).

The notifier is an observer of the event history (statement section 19): the store hands it every event
it appends, inside the same transaction, and it writes a notification row when the event needs a human.
So no stage calls it directly, and a notification exists exactly when its event does (outbox).

What needs a human:
- an incident that moved to Awaiting approval, Escalated or Needs review
- "Ask the author": the message to the person who made the causal change (author_asked)
- that person's answer (author_replied), so the on-call person sees it

Nothing is sent off this machine. The phone and the web read GET /api/notifications.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from cha_bagan.core.events import EventType, HistoryEvent

# status -> (kind, title). The title names the incident, so a lock screen alone says what to open.
_NEEDS_A_PERSON = {
    "AWAITING_APPROVAL": ("approval", "{id}: a fix waits for your approval"),
    "ESCALATED": ("escalated", "{id}: escalated, a person must act"),
    "NEEDS_REVIEW": ("review", "{id}: the cause needs a person's review"),
}


def on_event(event: HistoryEvent, db: sqlite3.Connection) -> None:
    """Called by the store for every event it appends, with the event's own transaction."""
    if event.seq is None:
        return
    if event.event_type is EventType.WATCH_ALERT:
        _watch_alert(event, db)
        return
    if event.incident_id is None:
        return
    data: dict[str, Any] = {}
    if event.event_type is EventType.STATUS_CHANGED:
        status = (event.after or {}).get("status")
        if status not in _NEEDS_A_PERSON:
            return
        kind, title = _NEEDS_A_PERSON[status]
        title = title.format(id=event.incident_id)
        row = db.execute("SELECT service, severity FROM incidents WHERE id = ?", (event.incident_id,)).fetchone()
        where = f"{row[0]}, {row[1]}. " if row and row[0] and row[1] else ""
        body = where + (event.note or "")
        data = {"status": status}
    elif event.event_type is EventType.AUTHOR_ASKED:
        kind = "ask_author"
        title = str(event.data.get("subject") or f"{event.incident_id}: a question about your change")
        body = str(event.data.get("body") or event.note)
        data = {"to": event.data.get("to"), "asked_by": event.actor}
    elif event.event_type is EventType.AUTHOR_REPLIED:
        kind = "author_replied"
        title = f"{event.incident_id}: {event.actor} answered"
        body = event.note
        data = {"from": event.actor}
    else:
        return
    db.execute(
        "INSERT OR IGNORE INTO notifications (event_seq, incident_id, kind, title, body, data, at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (event.seq, event.incident_id, kind, title, body.strip(), json.dumps(data, ensure_ascii=False),
         event.at.isoformat()),
    )


def _watch_alert(event: HistoryEvent, db: sqlite3.Connection) -> None:
    """A watch alert needs a person when it opens (firing). Its resolution is only recorded in the history."""
    if event.data.get("state") == "resolved":
        return
    data = {"service": event.data.get("service")}
    if event.data.get("incident"):  # the watcher opened a live run: the notification links to its incident
        data |= {"incident": event.data["incident"], "run_id": event.data.get("run_id"), "watch_alert": event.entity_id}
    db.execute(
        "INSERT OR IGNORE INTO notifications (event_seq, incident_id, kind, title, body, data, at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (event.seq, event.incident_id, "watch_alert", f"{event.incident_id}: {event.data.get('title', '')}",
         event.note.strip(), json.dumps(data, ensure_ascii=False),
         event.at.isoformat()),
    )


def _item(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": f"NTF-{row['seq']:04d}",
        "seq": row["seq"],
        "incident_id": row["incident_id"],
        "kind": row["kind"],
        "title": row["title"],
        "body": row["body"],
        "data": json.loads(row["data"]),
        "at": row["at"],
        "reply": json.loads(row["reply"]) if row["reply"] else None,
    }


def notifications(db: sqlite3.Connection, since: int = 0, limit: int = 100) -> list[dict[str, Any]]:
    """Notifications oldest first, so a poller keeps the last seq it saw. After `since` (a seq): the first `limit`
    after it. Without `since` (0): the newest `limit`, so a long history never hides a new message."""
    if since:
        sql, args = "SELECT * FROM notifications WHERE seq > ? ORDER BY seq LIMIT ?", (since, limit)
    else:
        sql, args = "SELECT * FROM (SELECT * FROM notifications ORDER BY seq DESC LIMIT ?) ORDER BY seq", (limit,)
    return [_item(r) for r in db.execute(sql, args).fetchall()]


def notification(db: sqlite3.Connection, notification_id: str) -> dict[str, Any] | None:
    try:
        seq = int(notification_id.removeprefix("NTF-"))
    except ValueError:
        return None
    return _one(db, "seq", seq)


def notification_for_event(db: sqlite3.Connection, event_seq: int) -> dict[str, Any] | None:
    """The notification an event wrote, if it needed a person."""
    return _one(db, "event_seq", event_seq)


def _one(db: sqlite3.Connection, column: str, value: int) -> dict[str, Any] | None:
    # `column` is one of the two fixed names above, never user input
    row = db.execute(f"SELECT * FROM notifications WHERE {column} = ?", (value,)).fetchone()
    return _item(row) if row else None


def set_reply(db: sqlite3.Connection, seq: int, text: str, actor: str, role: str, at: datetime) -> dict[str, Any]:
    """Store the reply to one notification, and return it as the notification shows it."""
    reply = {"text": text, "actor": actor, "role": role, "at": at.isoformat()}
    db.execute("UPDATE notifications SET reply = ? WHERE seq = ?", (json.dumps(reply, ensure_ascii=False), seq))
    return reply
