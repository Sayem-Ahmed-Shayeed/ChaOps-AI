"""R3: who is hurt and how badly: the blast radius, the service map and the severity."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dfield

from .enums import (
    ServiceRole,
    SeverityLevel,
)

# --------------------------------------------------------------------------- R3: blast radius and severity


@dataclass(frozen=True)
class ServiceImpact:
    service: str
    role: ServiceRole


@dataclass(frozen=True)
class RouteImpact:
    route: str
    requests: int
    errors: int
    error_rate: float | None


@dataclass(frozen=True)
class UserVisibleImpact:
    requests: int
    errors: int
    error_rate: float | None


@dataclass(frozen=True)
class InternalImpact:
    attempts: int
    failed_attempts: int
    error_rate: float | None


@dataclass(frozen=True)
class Amplification:
    part1_factor: float | None
    attempts_per_failed_request: float | None
    load_amplification: float | None
    counters: dict[str, float] = dfield(default_factory=dict)


@dataclass(frozen=True)
class TopologyNode:
    id: str
    role: ServiceRole


@dataclass(frozen=True)
class TopologyEdge:
    source: str
    target: str
    state: str  # "ok" or "failing"
    pinned_object: str | None = None


@dataclass
class Topology:
    nodes: list[TopologyNode] = dfield(default_factory=list)
    edges: list[TopologyEdge] = dfield(default_factory=list)


@dataclass
class BlastRadius:
    services: list[ServiceImpact]
    routes: list[RouteImpact]
    pods: list[str]
    merchants: list[str]
    user_visible: UserVisibleImpact
    internal: InternalImpact
    amplification: Amplification | None
    topology: Topology


@dataclass(frozen=True)
class Severity:
    level: SeverityLevel
    reason: str
    threshold_shown: float | None = None
