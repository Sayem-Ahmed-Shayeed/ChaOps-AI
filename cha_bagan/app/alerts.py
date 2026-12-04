"""The platform's own alerts (R13, PLAN.md section 10.3). Owner: Tomal (first version by Sayem).

Three rules, each firing and clearing, with every change kept in `alert_history`:
- page_threshold_crossed: an open incident whose burn rate crossed the page threshold.
- worker_stalled: the dead-man's switch. No worker heartbeat for 60 s, or a run waiting 120 s for the worker.
- our_action_reverted: an action we ran in the last hour was undone by a self-heal controller.

`evaluate` runs in the worker's heartbeat thread every few seconds, and in the API on every read of
/alerts, /platform or /metrics. The API side matters most for the worker rule: a stopped worker cannot
report its own stop, so the API notices that the heartbeat has gone old.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from cha_bagan.adapters.store.sqlite import Store

from .live_state import HEARTBEAT_KEY

HEARTBEAT_STOPPED_S = 60
QUEUE_STALLED_S = 120
REVERT_LOOKBACK = timedelta(hours=1)

TITLES = {
    "page_threshold_crossed": "An incident crossed the page threshold",
    "worker_stalled": "The worker stopped or fell behind (dead-man's switch)",
    "our_action_reverted": "A self-heal controller reverted our action",
}


@dataclass(frozen=True)
class Alert:
    name: str
    title: str
    firing: bool
    detail: str
    since: str | None  # when it last changed state


def _age_s(iso: str | None, now: datetime) -> float | None:
    if not iso:
        return None
    at = datetime.fromisoformat(iso)
    return (now - (at if at.tzinfo else at.replace(tzinfo=UTC))).total_seconds()


def _paging(store: Store) -> tuple[bool, str]:
    paging = [
        i for i in store.incidents()
        if i.get("status") != "RESOLVED" and ((i.get("burn") or {}).get("page"))
    ]
    if not paging:
        return False, "no open incident is paging"
    return True, ", ".join(f"{i['id']} ({i.get('service')})" for i in paging[:5])


def _worker(store: Store, now: datetime) -> tuple[bool, str]:
    reasons = []
    beat = store.get_state(HEARTBEAT_KEY)
    if beat is not None:
        age = (now - beat[1]).total_seconds()
        if age >= HEARTBEAT_STOPPED_S:
            reasons.append(f"no heartbeat for {round(age)} s")
    waiting = _age_s(store.job_summary().get("queued", {}).get("oldest_queued_at"), now)
    if waiting is not None and waiting >= QUEUE_STALLED_S:
        reasons.append(f"a run has waited {round(waiting)} s")
    if reasons:
        return True, "; ".join(reasons)
    return False, "heartbeat fresh and nothing waiting long" if beat else "no worker has started yet"


def _reverted(store: Store, now: datetime) -> tuple[bool, str]:
    reverted = [
        e for e in store.events_since("action_executed", now - REVERT_LOOKBACK)
        if ((e["data"].get("simulated") or {}).get("reverted_by"))
    ]
    if not reverted:
        return False, "no action of ours was reverted in the last hour"
    last = reverted[-1]
    return True, f"{last['incident_id']}: reverted by {last['data']['simulated']['reverted_by']}"


def evaluate(store: Store, now: datetime | None = None) -> list[Alert]:
    """Check the three rules and store every change of state. Safe to call from any process."""
    now = now or datetime.now(UTC)
    results = {
        "page_threshold_crossed": _paging(store),
        "worker_stalled": _worker(store, now),
        "our_action_reverted": _reverted(store, now),
    }
    for name, (firing, detail) in results.items():
        store.record_alert(name, firing, detail, now)
    last_change = {}
    for row in store.alert_history(limit=200):
        last_change.setdefault(row["alert"], row["at"])
    return [
        Alert(name, TITLES[name], firing, detail, last_change.get(name))
        for name, (firing, detail) in results.items()
    ]


def snapshot(store: Store) -> dict[str, Any]:
    """What GET /alerts returns: the three alerts now, and the newest changes first."""
    return {"alerts": [asdict(a) for a in evaluate(store)], "history": store.alert_history(limit=30)}
