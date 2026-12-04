"""R4: the recovery ladder and the safety labels of each action (PLAN.md section 6.5). Owner: Araf."""

from __future__ import annotations

import hashlib
import json

from .models import ActionParams, Attribution, BlastRadius, LadderLevel, Plan, to_jsonable

# Least invasive first. A plan never starts with "restart or scale the service that looks broken".
LADDER: tuple[LadderLevel, ...] = (
    LadderLevel.RETRY_WITH_BACKOFF,
    LadderLevel.REFRESH,
    LadderLevel.CIRCUIT_BREAK,
    LadderLevel.FALL_BACK,
    LadderLevel.ROLL_BACK,
    LadderLevel.QUARANTINE,
    LadderLevel.ESCALATE,
)


def action_hash(ladder_level: LadderLevel, action: str, target: str, params: ActionParams) -> str:
    """A stable hash of exactly what would run. An approval covers one hash and nothing else."""
    payload = json.dumps(
        {"ladder_level": ladder_level.value, "action": action, "target": target, "params": to_jsonable(params)},
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def propose_plan(incident_id: str, attribution: Attribution, blast: BlastRadius | None, world: dict) -> Plan:
    """The rules-only plan.

    TODO(Araf). Rules from PLAN.md section 6.5:
    - Walk the ladder from the bottom. Record each lower level you considered and why it does
      not apply (`Plan.considered`).
    - Every action carries all three labels: idempotency class, reversibility and blast radius.
      An action without them cannot be proposed.
    - A rollback sets the last known good value of every field the causal commit changed.
    - When a self-healing controller owns the object, propose the Git pull request instead of a
      direct change.
    - Gate results are added by gates.evaluate_gates, not here.
    """
    raise NotImplementedError("propose_plan: see PLAN.md section 6.5")
