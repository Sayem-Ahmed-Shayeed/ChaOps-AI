"""Notifications for the on-call phone and the web inbox (signature move 8). Owner: Tomal (written by Sayem).

GET /notifications?since=SEQ polls: oldest first, so a client keeps the last seq it saw. Without `since` it
returns the newest `limit` messages, still oldest first.
POST /notifications/{id}/reply answers one: an operator any message, a service owner only a question to the author
(the author answers as a service owner). POST /incidents/{id}/ask-author drafts and records the
question to the person who made the causal change. Nothing leaves this machine.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from cha_bagan.adapters.reasoning.texts import LANGS
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app import notifications, settings
from cha_bagan.app.change import Refused
from cha_bagan.core.models import Role

from ..errors import ApiError, forbidden, not_found, validation_error
from ..identity import OPERATORS, Identity, check_role, get_identity
from ..store import get_store

router = APIRouter(tags=["notifications"])


class Reply(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class AskAuthor(BaseModel):
    message: str = Field(default="", max_length=2000)
    lang: str | None = None


def _call(what: str, function, *args: Any) -> Any:
    """`what` names the record a NOT_FOUND refusal is about."""
    try:
        return function(*args)
    except Refused as refused:
        if refused.code == "NOT_FOUND":
            raise not_found(what, refused.detail) from None
        raise ApiError(409, refused.code, "Refused", refused.detail) from None


@router.get("/notifications")
def list_notifications(
    since: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500), store: Store = Depends(get_store)
) -> list[dict[str, Any]]:
    return notifications.with_state(store, store.notifications(since, limit))


@router.post("/notifications/{notification_id}/reply")
def reply(
    notification_id: str,
    body: Reply,
    identity: Identity = Depends(get_identity),
    store: Store = Depends(get_store),
) -> dict[str, Any]:
    check_role(identity, (*OPERATORS, Role.SERVICE_OWNER))
    if identity.role not in OPERATORS:  # a service owner answers a question to the author, nothing else
        item = store.notification(notification_id)
        if item is None:
            raise not_found("notification", notification_id)
        if item["kind"] != "ask_author":
            raise forbidden(OPERATORS, identity.role)
    who = (identity.actor, identity.role.value)
    return _call("notification", notifications.reply, store, notification_id, body.text, *who)


@router.post("/incidents/{incident_id}/ask-author")
def ask_author(
    incident_id: str,
    body: AskAuthor,
    identity: Identity = Depends(get_identity),
    store: Store = Depends(get_store),
) -> dict[str, Any]:
    check_role(identity, OPERATORS)
    lang = body.lang or str(settings.current_settings(store).get("language", "en"))
    if lang not in LANGS:
        raise validation_error("lang", f"must be one of {', '.join(LANGS)}")
    who = (identity.actor, identity.role.value)
    return _call("incident", notifications.ask_author, store, incident_id, body.message, lang, *who)
