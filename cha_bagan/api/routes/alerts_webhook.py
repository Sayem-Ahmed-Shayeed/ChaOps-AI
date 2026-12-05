"""POST /api/alerts/webhook: Prometheus Alertmanager webhook, format version 4 (PLAN.md section 7, watcher).

Owner: Tomal. Authentication: `Authorization: Bearer <token>`, compared in constant time with the value of
CHA_BAGAN_WEBHOOK_TOKEN. Without that variable the endpoint refuses everything. The token is never logged.
A firing alert opens a watch alert (app/watch.py), a resolved one is recorded on the open one. With watch_mode
on and telemetry live, a firing alert also opens a live run and its incident (app/live_runs.py). Label and
annotation text is data: it goes into a notification, never into a prompt.
"""

from __future__ import annotations

import hmac
import os
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app import watch

from ..errors import ApiError, validation_error
from ..store import get_store

router = APIRouter(tags=["alerts"])
TOKEN_ENV = "CHA_BAGAN_WEBHOOK_TOKEN"


class AlertmanagerAlert(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: Literal["firing", "resolved"]
    labels: dict[str, str]
    annotations: dict[str, str] = Field(default_factory=dict)
    startsAt: str = Field(min_length=1, max_length=64)
    fingerprint: str = Field(min_length=1, max_length=200)


class AlertmanagerPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: str = Field(min_length=1, max_length=8)
    status: Literal["firing", "resolved"]
    alerts: list[AlertmanagerAlert] = Field(min_length=1, max_length=200)


def _check_token(request: Request) -> None:
    expected = os.environ.get(TOKEN_ENV, "")
    if not expected:
        raise ApiError(503, "WEBHOOK_DISABLED", "The alert webhook is not configured",
                       f"Set {TOKEN_ENV} where the API runs. Until then every call is refused")
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(given.strip().encode(), expected.encode()):
        raise ApiError(401, "UNAUTHORIZED", "The webhook token is missing or wrong",
                       "Send the header Authorization: Bearer <token>")


def _validate(raw: Any) -> AlertmanagerPayload:
    try:
        payload = AlertmanagerPayload.model_validate(raw)
    except ValidationError as exc:
        error = exc.errors()[0]
        where = ".".join(str(part) for part in error.get("loc", ()))
        raise validation_error(where or "body", error.get("msg", "not valid")) from exc
    for index, alert in enumerate(payload.alerts):
        for key in ("alertname", "service", "severity"):
            if not alert.labels.get(key, "").strip():
                raise validation_error(f"alerts.{index}.labels.{key}", "required")
    return payload


@router.post("/alerts/webhook")
async def alertmanager_webhook(request: Request, store: Store = Depends(get_store)) -> dict[str, Any]:
    _check_token(request)
    try:
        raw = await request.json()
    except ValueError as exc:
        raise validation_error("body", "not JSON") from exc
    payload = _validate(raw)
    now = datetime.now(UTC)
    opened: list[str] = []
    resolved: list[str] = []
    for alert in payload.alerts:
        if alert.status == "firing":
            alert_id = watch.open_from_alert(store, {
                "labels": alert.labels, "startsAt": alert.startsAt, "fingerprint": alert.fingerprint,
            }, now)
            if alert_id:
                opened.append(alert_id)
        else:
            alert_id = watch.resolve_fingerprint(store, alert.fingerprint, now)
            if alert_id:
                resolved.append(alert_id)
    return {
        "received": len(payload.alerts),
        "opened": opened,
        "resolved": resolved,
        "not_opened": sum(1 for a in payload.alerts if a.status == "firing") - len(opened),
        "incidents": [i for i in (watch.opened_incident(store, a) for a in opened) if i],
        "investigation": watch.investigation(store),
    }
