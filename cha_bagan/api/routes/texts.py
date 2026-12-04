"""The incident in words, in English or Bangla (signature move 1, R14). Owner: Tomal (written by Sayem).

The text comes from Muhon's adapters/reasoning/texts.py, built from the stored incident and its history.
Nothing here calls the model, so the Bangla text cannot invent a number or a cause, and it works with the
AI down. `lang` defaults to the platform's `language` setting.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from cha_bagan.adapters.reasoning.texts import LANGS, incident_narrative, incident_report
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app import settings
from cha_bagan.app.decode import from_json
from cha_bagan.core.models import IncidentDetail

from ..errors import not_found, validation_error
from ..store import get_store

router = APIRouter(tags=["texts"])


def _detail(store: Store, incident_id: str) -> IncidentDetail:
    stored = store.incident(incident_id)
    if stored is None:
        raise not_found("incident", incident_id)
    return from_json(IncidentDetail, stored)


def _lang(store: Store, lang: str | None) -> str:
    if lang is None:
        return str(settings.current_settings(store).get("language", "en"))
    if lang not in LANGS:
        raise validation_error("lang", f"must be one of {', '.join(LANGS)}")
    return lang


@router.get("/incidents/{incident_id}/narrative")
def narrative(incident_id: str, lang: str | None = None, store: Store = Depends(get_store)) -> dict[str, Any]:
    """The explanation shown on the incident page."""
    chosen = _lang(store, lang)
    return {"incident_id": incident_id, "lang": chosen, "text": incident_narrative(_detail(store, incident_id), chosen)}


@router.get("/incidents/{incident_id}/report", response_model=None)
def report(
    incident_id: str, lang: str | None = None, download: bool = False, store: Store = Depends(get_store)
) -> dict[str, Any] | Response:
    """The one-click report as Markdown. `download=true` sends it as a .md file."""
    chosen = _lang(store, lang)
    markdown = incident_report(_detail(store, incident_id), chosen, store.incident_events(incident_id))
    filename = f"{incident_id}-report-{chosen}.md"
    if download:
        return Response(
            markdown,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return {"incident_id": incident_id, "lang": chosen, "filename": filename, "markdown": markdown}
