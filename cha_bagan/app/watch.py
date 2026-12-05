"""The watcher: opens watch alerts by itself, from live telemetry or from the alerts a company already has.

Owner: Tomal. See docs/watcher.md.

Two sources open a watch alert, both recorded as a `watch_alert` event with the actor `watcher`:
- the sweep: while `watch_mode` is `on`, each service in the SLO file is checked against live Prometheus.
  The paging decision is the burn-rate ladder of core/budget.py (`compute_burn`, the same `page` field that
  app/alerts.py reads), evaluated on a 1 hour and a 5 minute window, and both must page.
- the webhook: a firing Alertmanager alert (api/routes/alerts_webhook.py) calls `open_from_alert`.

A watch alert is not an incident: no run can be started for a live window (only scenario loads create runs),
so the watcher writes the alert, and the notifier writes the notification that the on-call person sees.
Nothing here approves or runs a fix. Every gate stays where it is.

State lives in platform_state under `watch_state`. Every change of it is made in one transaction with its event.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from typing import Any, Protocol

from cha_bagan.adapters.config_files import CONFIG_DIR, read_yaml
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.adapters.telemetry_live import LiveTelemetryStore
from cha_bagan.adapters.telemetry_live.backends import TelemetryUnavailable
from cha_bagan.core.budget import compute_burn
from cha_bagan.core.config import ServiceSlo, SloConfig
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.models import Counts, SliResult

from .settings import current_settings, slo_config

STATE_KEY = "watch_state"
ACTOR = "watcher"
ROLE = "auto_agent"
SHORT_WINDOW_S = 300
LONG_WINDOW_S = 3600
SEEN_LIMIT = 500
DISPLAY_TZ = timezone(timedelta(hours=6))  # the team's clock (PLAN.md section 6.1: BST, +06:00)


class BurnSource(Protocol):
    """Where the sweep reads requests and 5xx answers from. Live: the Prometheus backend. Tests: a fake."""

    def error_counts(self, service: str, window_s: int, at: datetime) -> tuple[int, int]: ...


def watch_config() -> dict[str, Any]:
    """The `watch:` block of config/app.yaml. Read here so the shared config classes stay as they are."""
    block = read_yaml(CONFIG_DIR / "app.yaml").get("watch") or {}
    return {
        "interval_seconds": int(block.get("interval_seconds", 60)),
        "cooldown_seconds": int(block.get("cooldown_seconds", 900)),
    }


def mode(store: Store) -> str:
    return str(current_settings(store).get("watch_mode", "off"))


def live_source(store: Store) -> BurnSource | None:
    """The Prometheus backend when Settings says telemetry is live, else None (the sweep then does nothing)."""
    if not isinstance(store, LiveTelemetryStore) or store.telemetry_adapter() != "live":
        return None
    return store.prometheus


def _sli(total: int, errors: int) -> SliResult:
    counts = Counts.of(total, errors)
    return SliResult(
        measured_at="gateway-edge",
        path="metrics",
        window=None,
        raw=counts,
        exclusions=[],
        user_visible=counts,
        no_data=counts.total <= 0,
    )


def paging(source: BurnSource, service: str, slo: ServiceSlo, config: SloConfig, now: datetime) -> tuple[bool, float]:
    """The page decision of the ladder, on both windows. Returns (pages, the 1 hour burn for the message)."""
    long_total, long_errors = source.error_counts(service, LONG_WINDOW_S, now)
    short_total, short_errors = source.error_counts(service, SHORT_WINDOW_S, now)
    long_burn = compute_burn(_sli(long_total, long_errors), slo, config,
                             data_seconds=LONG_WINDOW_S, requests_per_second=None)
    short_burn = compute_burn(_sli(short_total, short_errors), slo, config,
                              data_seconds=SHORT_WINDOW_S, requests_per_second=None)
    burn = long_burn.single_window.burn or 0.0
    return bool(long_burn.page and short_burn.page), burn


def _load(db) -> dict[str, Any]:
    row = db.execute("SELECT value FROM platform_state WHERE key = ?", (STATE_KEY,)).fetchone()
    if row is None:
        return {"seen": {}, "open": {}, "closed_at": {}}
    state = json.loads(row[0])
    state.setdefault("seen", {})
    state.setdefault("open", {})
    state.setdefault("closed_at", {})
    return state


def _save(db, state: dict[str, Any], now: datetime) -> None:
    if len(state["seen"]) > SEEN_LIMIT:  # keep the newest fingerprints only
        state["seen"] = dict(list(state["seen"].items())[-SEEN_LIMIT:])
    db.execute(
        "INSERT INTO platform_state (key, value, at) VALUES (?, ?, ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value, at = excluded.at",
        (STATE_KEY, json.dumps(state, ensure_ascii=False), now.isoformat()),
    )


def _event(store: Store, db, alert_id: str, state: str, title: str, note: str, service: str, now: datetime,
           **data: Any) -> None:
    store.append(
        HistoryEvent(
            event_type=EventType.WATCH_ALERT,
            entity_type="watch",
            entity_id=alert_id,
            incident_id=alert_id,  # the notifier keys its rows by this id
            actor=ACTOR,
            role=ROLE,
            at=now,
            note=note,
            data={"state": state, "title": title, "service": service, **data},
        ),
        tx=db,
    )


def open_alert(store: Store, service: str, source: str, summary: str, now: datetime,
               fingerprint: str | None = None, cooldown_s: int = 0) -> str | None:
    """Open one watch alert for a service. None when the service already has one, the fingerprint is known,
    or the service closed one less than `cooldown_s` ago. Returns the new alert id."""
    with store.transaction() as db:
        state = _load(db)
        if fingerprint and fingerprint in state["seen"]:
            return None
        if service in state["open"]:
            if fingerprint:
                state["seen"][fingerprint] = state["open"][service]["id"]
                _save(db, state, now)
            return None
        closed = state["closed_at"].get(service)
        if cooldown_s and closed and (now - datetime.fromisoformat(closed)).total_seconds() < cooldown_s:
            return None
        alert_id = store.next_id("WCH", db)
        state["open"][service] = {"id": alert_id, "source": source, "since": now.isoformat(),
                                  "fingerprint": fingerprint, "summary": summary}
        if fingerprint:
            state["seen"][fingerprint] = alert_id
        _save(db, state, now)
        title = f"{service} is burning its error budget"
        _event(store, db, alert_id, "firing", title, summary, service, now, source=source, fingerprint=fingerprint)
    return alert_id


def close_alert(store: Store, service: str, now: datetime, source: str | None = None) -> str | None:
    """Close the open watch alert of a service (only one with this source, when given). Starts its cooldown."""
    with store.transaction() as db:
        state = _load(db)
        current = state["open"].get(service)
        if current is None or (source and current["source"] != source):
            return None
        del state["open"][service]
        state["closed_at"][service] = now.isoformat()
        _save(db, state, now)
        _event(store, db, current["id"], "resolved", f"{service} is no longer burning", "resolved",
               service, now, source=current["source"])
    return current["id"]


def resolve_fingerprint(store: Store, fingerprint: str, now: datetime) -> str | None:
    """A webhook alert resolved: record it on the open watch alert that it opened, if there is one."""
    with store.transaction() as db:
        state = _load(db)
        alert_id = state["seen"].get(fingerprint)
        service = next((s for s, o in state["open"].items() if o["id"] == alert_id), None)
        if service is None:
            return None
        del state["open"][service]
        state["closed_at"][service] = now.isoformat()
        _save(db, state, now)
        _event(store, db, alert_id, "resolved", f"{service} alert resolved", "resolved", service, now,
               source="webhook", fingerprint=fingerprint)
    return alert_id


def _when(now: datetime) -> str:
    return now.astimezone(DISPLAY_TZ).strftime("%H:%M")


def sweep(store: Store, source: BurnSource, now: datetime | None = None, *, force: bool = False) -> dict[str, Any]:
    """Check every service once. Does nothing unless watch_mode is on. Skips when the last sweep is too recent."""
    now = now or datetime.now(UTC)
    if mode(store) != "on":
        return {"mode": "off", "swept": False}
    cfg = watch_config()
    with store.transaction() as db:
        last = _load(db).get("last_sweep")
    if not force and last and (now - datetime.fromisoformat(last)).total_seconds() < cfg["interval_seconds"]:
        return {"mode": "on", "swept": False, "reason": "interval not reached"}

    slo = slo_config(store)
    result: dict[str, Any] = {"mode": "on", "swept": True, "services": {}}
    for service, service_slo in slo.services.items():
        try:
            pages, burn = paging(source, service, service_slo, slo, now)
        except TelemetryUnavailable as problem:
            result["services"][service] = {"checked": False, "problem": str(problem)[:200]}
            continue
        if pages:
            summary = f"Sardar saw {service} burning at {burn:.0f}x since {_when(now)} BST. Load a run to investigate"
            opened = open_alert(store, service, "sweep", summary, now, cooldown_s=cfg["cooldown_seconds"])
            result["services"][service] = {"checked": True, "pages": True, "burn": round(burn, 1), "opened": opened}
        else:
            closed = close_alert(store, service, now, source="sweep")
            result["services"][service] = {"checked": True, "pages": False, "closed": closed}

    result["at"] = now.isoformat()
    with store.transaction() as db:
        state = _load(db)
        state["last_sweep"] = now.isoformat()
        state["last_result"] = result
        _save(db, state, now)
    return result


def maybe_sweep(store: Store, now: datetime | None = None) -> dict[str, Any] | None:
    """The worker's entry point: sweep when the watcher is on and telemetry is live. None when nothing ran."""
    if mode(store) != "on":
        return None
    source = live_source(store)
    if source is None:
        return None
    return sweep(store, source, now)


def open_from_alert(store: Store, alert: dict[str, Any], now: datetime) -> str | None:
    """A firing webhook alert: open a watch alert for its service, once per fingerprint and service."""
    labels = alert.get("labels") or {}
    service = str(labels.get("service", "")).strip()
    name = str(labels.get("alertname", "")).strip()
    starts = str(alert.get("startsAt", "")).strip()
    summary = f'Sardar saw {service} firing "{name[:80]}" since {starts[:16]}. Load a run to investigate'
    return open_alert(store, service, "webhook", summary, now, fingerprint=str(alert["fingerprint"]))


def snapshot(store: Store) -> dict[str, Any]:
    """What GET /api/watch returns."""
    with store.transaction() as db:
        state = _load(db)
    cfg = watch_config()
    return {
        "mode": mode(store),
        "interval_seconds": cfg["interval_seconds"],
        "cooldown_seconds": cfg["cooldown_seconds"],
        "last_sweep_at": state.get("last_sweep"),
        "last_result": state.get("last_result"),
        "open_alerts": [{"service": s, **o} for s, o in state["open"].items()],
    }
