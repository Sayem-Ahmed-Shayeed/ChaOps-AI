"""The service catalog in the app: a cached read, and what it says about one incident. Owner: Tomal.

Off by default: with `catalog_adapter: none` every function here returns None, and the incident
response gets no `catalog` key. The core rules (severity, attribution, blast radius) never read this
module. The catalog only adds information next to them.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from cha_bagan.adapters.catalog.backstage import make_catalog
from cha_bagan.adapters.clock import WallClock
from cha_bagan.adapters.config_files import load_catalog
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.ports import CatalogService, CatalogUnavailable
from cha_bagan.paths import REPO_ROOT

from . import settings

DEFAULT_REFRESH_S = 300


class Clock(Protocol):
    def now(self) -> datetime: ...


@dataclass
class CatalogState:
    """One read of the catalog, kept until its refresh interval has passed."""

    adapter: str
    read_at: datetime
    source: str | None = None
    services: dict[str, CatalogService] = field(default_factory=dict)
    problems: tuple[str, ...] = ()
    error: str | None = None  # set when the catalog could not be read


_CACHE: dict[str, CatalogState] = {}
_LOCK = threading.Lock()


def _refresh_seconds(config: dict[str, Any]) -> float:
    try:
        return max(0.0, float(config.get("refresh_seconds", DEFAULT_REFRESH_S)))
    except (TypeError, ValueError):
        return float(DEFAULT_REFRESH_S)


def current_catalog(store: Store, clock: Clock | None = None) -> CatalogState | None:
    """The catalog in force, read at most once per refresh interval. None when the catalog is off."""
    adapter = str(settings.current_settings(store).get("catalog_adapter", "none"))
    if adapter == "none":
        return None
    config = load_catalog()
    now = (clock or WallClock()).now()
    key = adapter + "|" + json.dumps(config, sort_keys=True, default=str)
    with _LOCK:
        cached = _CACHE.get(key)
        if cached is not None and (now - cached.read_at).total_seconds() < _refresh_seconds(config):
            return cached
        state = _read(adapter, config, REPO_ROOT, now)
        _CACHE[key] = state
        return state


def _read(adapter: str, config: dict[str, Any], root: Path, now: datetime) -> CatalogState:
    try:
        source = make_catalog(adapter, config, root)
        if source is None:
            raise CatalogUnavailable(f"unknown catalog adapter {adapter}")
        read = source.read(now)
    except CatalogUnavailable as exc:
        return CatalogState(adapter=adapter, read_at=now, error=str(exc))
    except (TypeError, ValueError) as exc:
        return CatalogState(adapter=adapter, read_at=now, error=f"config/catalog.yaml is not usable ({exc})")
    return CatalogState(
        adapter=adapter,
        read_at=read.read_at,
        source=read.source,
        services={service.name: service for service in read.services},
        problems=read.problems,
    )


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat().replace("+00:00", "Z") if moment else None


def _service_json(service: CatalogService) -> dict[str, Any]:
    return {
        "name": service.name,
        "owner_team": service.owner_team,
        "oncall": service.oncall,
        "pagerduty_service_id": service.pagerduty_service_id,
        "tier": service.tier,
        "lifecycle": service.lifecycle,
        "system": service.system,
        "depends_on": list(service.depends_on),
        "slo_ref": service.slo_ref,
        "source": service.source,
        "description": service.description,
    }


def catalog_listing(state: CatalogState | None) -> dict[str, Any]:
    """GET /api/catalog/services. Every text is plain data."""
    if state is None:
        return {"adapter": "none", "enabled": False, "source": None, "read_at": None, "error": None,
                "problems": [], "services": []}
    return {
        "adapter": state.adapter,
        "enabled": True,
        "source": state.source,
        "read_at": _iso(state.read_at),
        "error": state.error,
        "problems": list(state.problems),
        "services": [_service_json(s) for s in sorted(state.services.values(), key=lambda s: s.name)],
    }


def _traced_callers(blast: dict[str, Any] | None, service: str) -> set[str] | None:
    """Callers of `service` in the traces. None when the incident has no blast radius to compare with."""
    if not isinstance(blast, dict):
        return None
    topology = blast.get("topology") or {}
    edges = topology.get("edges") or []
    return {str(e.get("source")) for e in edges if isinstance(e, dict) and e.get("target") == service}


def incident_catalog_block(state: CatalogState | None, incident: dict[str, Any]) -> dict[str, Any] | None:
    """The `catalog` block of the incident response. None when the catalog is off, so the response is unchanged."""
    if state is None:
        return None
    service_name = str(incident.get("service", ""))
    base: dict[str, Any] = {"adapter": state.adapter, "source": state.source, "read_at": _iso(state.read_at)}
    if state.error is not None:
        return base | {"status": "unavailable", "service": service_name, "reason": state.error,
                       "text": "catalog unavailable"}
    entry = state.services.get(service_name)
    if entry is None:
        return base | {"status": "not_listed", "service": service_name, "text": "not in the catalog"}
    dependents = sorted(s.name for s in state.services.values() if service_name in s.depends_on)
    traced = _traced_callers(incident.get("blast_radius"), service_name)
    differences: list[dict[str, str]] = []
    if traced is not None:
        for name in dependents:
            if name not in traced:
                differences.append({"kind": "catalog_only", "service": name, "text":
                                    f"the catalog says {name} depends on {service_name}, but no trace showed it"})
        for name in sorted(traced - set(dependents)):
            differences.append({"kind": "trace_only", "service": name, "text":
                                f"the traces show {name} calling {service_name}, but the catalog does not list it"})
    return base | {
        "status": "listed",
        "service": service_name,
        "owner_team": entry.owner_team,
        "oncall": entry.oncall,
        "pagerduty_service_id": entry.pagerduty_service_id,
        "tier": entry.tier,
        "lifecycle": entry.lifecycle,
        "system": entry.system,
        "slo_ref": entry.slo_ref,
        "depends_on": list(entry.depends_on),
        "dependents": dependents,
        "differences": differences,
    }
