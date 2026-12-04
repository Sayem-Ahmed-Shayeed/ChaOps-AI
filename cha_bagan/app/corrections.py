"""Operator corrections kept between runs (R14): a confirmed or declined cause is remembered and reused.

A reviewer's decision on a cause becomes a Correction (core/agent.py). Later runs pass every stored
correction to the agent, which cites the ones about an object, field or change in its own evidence
("earlier operator correction COR-0001 ..."), whichever adapter answers. Kept as one platform-state
row, because there are only a handful and they are read whole.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any

from cha_bagan.adapters.clock import WallClock
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.agent import Correction, correction_from_decision
from cha_bagan.core.models import Attribution

KEY = "operator_corrections"


def stored(store: Store) -> list[Correction]:
    state = store.get_state(KEY)
    items = state[0].get("items", []) if state else []
    return [Correction(**{**item, "at": datetime.fromisoformat(item["at"])}) for item in items]


def remember(
    store: Store, incident_id: str, decision: str, attribution: Attribution | None, *, note: str, actor: str, role: str
) -> Correction:
    """Store one decision. Call it after the decision's own transaction has committed."""
    existing = stored(store)
    now = WallClock().now()
    correction = correction_from_decision(
        f"COR-{len(existing) + 1:04d}", incident_id, decision, attribution, note=note, actor=actor, role=role, at=now
    )
    items: list[dict[str, Any]] = [_row(c) for c in existing] + [_row(correction)]
    store.put_state(KEY, {"items": items}, now)
    return correction


def _row(correction: Correction) -> dict[str, Any]:
    return {**asdict(correction), "at": correction.at.isoformat()}
