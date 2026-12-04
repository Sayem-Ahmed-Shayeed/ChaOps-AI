"""Ask Sardar: a read-only chat about one incident. Owner: Tomal.

POST /incidents/{id}/chat with {"question", "history" (at most 6 turns), "lang"} answers
{"answer", "source": "claude" | "rules", "evidence_ids", "note"}. Any role may ask: nothing is written,
no event is appended and nothing runs. `lang` defaults to the platform's `language` setting.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app import chat, settings

from ..errors import not_found, validation_error
from ..store import get_store

router = APIRouter(tags=["chat"])


class Turn(BaseModel):
    role: Literal["user", "sardar"]
    text: str = Field(max_length=2000)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    history: list[Turn] = Field(default_factory=list, max_length=6)
    lang: Literal["en", "bn"] | None = None


@router.post("/incidents/{incident_id}/chat")
def ask_sardar(incident_id: str, body: Question, store: Store = Depends(get_store)) -> dict[str, Any]:
    """One answer drawn only from this incident's checked, stored data, with the evidence IDs behind it."""
    if not body.question.strip():
        raise validation_error("question", "must not be empty")
    stored = store.incident(incident_id)
    if stored is None:
        raise not_found("incident", incident_id)
    lang = body.lang or str(settings.current_settings(store).get("language", "en"))
    if lang not in ("en", "bn"):
        lang = "en"
    history = [(turn.role, turn.text) for turn in body.history]
    return chat.ask(store, stored, body.question, history, lang)
