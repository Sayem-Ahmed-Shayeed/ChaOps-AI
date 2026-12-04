"""R4 and R5: the safety gates, a Chain of Responsibility (PLAN.md section 6.6). Owner: Araf.

Every gate is evaluated and every result is returned, so the UI can show the whole strip.
A new gate must need no change to the others: add a function and one entry in GATES.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime
from typing import Any

from .config import AutonomyConfig, SafetyConfig
from .models import BlastRadius, Cause, GateDecision, GateResult, PlanAction

GATE_ORDER: tuple[str, ...] = (
    "target-validity",  # our own gate: refuse a value that is invalid or known bad (a rollback to 0)
    "human-recency",  # hold: an identified human changed the target 30 minutes or less ago
    "emergency",  # hold: the change matches the emergency pattern or is_emergency is true
    "self-heal-ownership",  # refuse a direct change to an object a self-healing controller owns
    "sync-window",  # deny window: warn for a direct change, hold for a Git change
    "idempotency",  # hold: the action is non-idempotent or irreversible
    "blast-radius",  # refuse: the target is outside the incident's blast radius
    "autonomy-level",  # L0 refuse, L1 and L2 hold, L3 pass. The kill switch forces L0
    "approval",  # any hold above needs a recorded approval for this exact action hash
)


@dataclass
class GateContext:
    """What the gates need to know. Built by the pipeline for one action at one moment."""

    now: datetime  # the scenario clock, so "22 minutes ago" stays true during the demo
    safety: SafetyConfig
    autonomy: AutonomyConfig
    cause: Cause | None = None  # the change this action would undo
    controllers: list[dict[str, Any]] = dfield(default_factory=list)  # from the run's context
    sync_windows: list[dict[str, Any]] = dfield(default_factory=list)
    blast_radius: BlastRadius | None = None
    known_good_values: dict[str, str] = dfield(default_factory=dict)  # "Kind/name:field" -> value
    known_bad_values: dict[str, str] = dfield(default_factory=dict)
    approved_hashes: set[str] = dfield(default_factory=set)  # hashes approved by a permitted role
    human_principals: list[str] | None = None  # from the run, when it lists them
    declared_emergency_pattern: str | None = None  # the run's own pattern overrides the config


Gate = Callable[[PlanAction, GateContext], GateResult]

# name -> gate function. TODO(Araf): implement one function per name in GATE_ORDER.
GATES: dict[str, Gate] = {}


def evaluate_gates(action: PlanAction, ctx: GateContext) -> GateDecision:
    """Run every gate in order and decide.

    TODO(Araf). Rules from PLAN.md section 6.6:
    - Any refuse gives "refused". Otherwise any hold gives "held". Otherwise "ready".
    - `stopped_at` is the first gate that did not pass.
    - A valid approval turns holds into passes. It never overrides a refuse.
    - The gates run again at execution time, because the level or the kill switch may have changed.
    - 30 minutes or less counts as recent. A change dated after `ctx.now` is suspicious: hold.
    - An unknown author ("unknown <dev@laptop.local>", unsigned commits) holds for review.
    - Our own identity is neither a human nor another controller.
    """
    raise NotImplementedError("evaluate_gates: see PLAN.md section 6.6")
