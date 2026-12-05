"""The settings in force (PLAN.md section 6.2). Owner: Tomal.

The config files give the starting values. A change through the API is stored in the database
and wins from then on. Files are never re-read over a stored change, and a refused change
leaves the last good settings active.
"""

from __future__ import annotations

from typing import Any

from cha_bagan.adapters.clock import WallClock
from cha_bagan.adapters.config_files import load_agent, load_app, load_catalog, read_yaml
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.config import ConfigError, SloConfig
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.models import AutonomyLevel
from cha_bagan.core.sli import compute_sli
from cha_bagan.paths import CONFIG_DIR

from .pipeline import recompute_open_incidents

SLO_KEYS = ("reading", "long_window_assumption")  # shown in settings, stored in the SLO document
OPERATOR_KEYS = frozenset({"kill_switch", "autonomy_default", "autonomy_per_action"})
_CHOICES = {
    "reading": ("corrected", "part1"),
    "long_window_assumption": ("rate_held", "clean_before"),
    "reasoning_adapter": ("llm", "rules", "fault"),
    "telemetry_adapter": ("fixture", "live"),
    "remediation_adapter": ("simulator", "git", "kubernetes"),
    "catalog_adapter": ("none", "backstage_files", "backstage_api"),
    "language": ("en", "bn"),
    "autonomy_default": tuple(level.value for level in AutonomyLevel),
    "watch_mode": ("off", "on"),
}


def slo_document(store: Store) -> dict[str, Any]:
    document = store.get_setting("slo") or read_yaml(CONFIG_DIR / "slo.yaml")
    for rule in document.get("exclusions") or []:
        rule.setdefault("metric_match", None)
    return document


def slo_config(store: Store) -> SloConfig:
    return SloConfig.from_dict(slo_document(store))


def _checked(document: dict[str, Any]) -> SloConfig:
    """Parse a new SLO document, turning every kind of mistake into ConfigError."""
    try:
        config = SloConfig.from_dict(document)
        compute_sli([], config.exclusions)  # an unknown field in a rule shows up only here
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise ConfigError(f"slo: {exc}") from exc
    return config


def _event(event_type: EventType, entity: str, actor: str, role: str, before: Any, after: Any) -> HistoryEvent:
    return HistoryEvent(
        event_type=event_type,
        entity_type="config",
        entity_id=entity,
        actor=actor,
        role=role,
        at=WallClock().now(),
        note=f"{entity} changed",
        before=before,
        after=after,
    )


def save_slo(store: Store, document: dict[str, Any], actor: str, role: str) -> dict[str, Any]:
    config = _checked(document)
    before = slo_document(store)
    with store.transaction() as tx:
        store.put_setting("slo", document, tx)
        store.append(_event(EventType.CONFIG_CHANGED, "slo", actor, role, before, document), tx=tx)
        recompute_open_incidents(store, config, actor, role, tx)
    _recheck_gates(store, actor, role)
    return slo_document(store)


def _recheck_gates(store: Store, actor: str, role: str) -> None:
    """Waiting fixes see the new values, once they are committed."""
    from .commands import recheck_waiting  # commands imports this module, so it is imported here

    recheck_waiting(store, actor, role)


def current_settings(store: Store) -> dict[str, Any]:
    agent, app, slo = load_agent(), load_app(), slo_config(store)
    defaults = {
        "kill_switch": agent.autonomy.kill_switch,
        "autonomy_default": agent.autonomy.default.value,
        "autonomy_per_action": {action: level.value for action, level in agent.autonomy.per_action.items()},
        "reasoning_adapter": agent.reasoning.adapter,
        "telemetry_adapter": app.adapters.get("telemetry", "fixture"),
        "remediation_adapter": app.adapters.get("remediation", "simulator"),
        "catalog_adapter": str(load_catalog().get("catalog_adapter", "none")),
        "language": app.language,
        "watch_mode": "off",  # the watcher is off until someone turns it on in Settings
    }
    return {
        "reading": slo.reading.value,
        "long_window_assumption": slo.long_window_assumption,
        **defaults,
        **(store.get_setting("settings") or {}),
    }


def changed_keys(store: Store, wanted: dict[str, Any]) -> dict[str, Any]:
    """Check a settings patch and return only the values that differ from the ones in force."""
    current = current_settings(store)
    changes = {}
    for key, value in wanted.items():
        if key not in current:
            raise ConfigError(f"{key}: not a setting")
        if value == current[key]:
            continue
        if key == "kill_switch":
            if not isinstance(value, bool):
                raise ConfigError("kill_switch: must be true or false")
        elif key == "autonomy_per_action":
            levels = _CHOICES["autonomy_default"]
            if not isinstance(value, dict) or any(level not in levels for level in value.values()):
                raise ConfigError(f"autonomy_per_action: every level must be one of {', '.join(levels)}")
        elif value not in _CHOICES[key]:
            raise ConfigError(f"{key}: use one of {', '.join(_CHOICES[key])}")
        changes[key] = value
    return changes


def save_settings(store: Store, changes: dict[str, Any], actor: str, role: str) -> dict[str, Any]:
    """Apply values already checked by changed_keys."""
    if not changes:
        return current_settings(store)
    before = current_settings(store)
    document = slo_document(store)
    slo_changes = {key: changes[key] for key in SLO_KEYS if key in changes}
    config = _checked(document | slo_changes)
    stored = (store.get_setting("settings") or {}) | {k: v for k, v in changes.items() if k not in SLO_KEYS}
    with store.transaction() as tx:
        store.put_setting("settings", stored, tx)
        if slo_changes:
            store.put_setting("slo", document | slo_changes, tx)
        old = {key: before[key] for key in changes}
        store.append(_event(EventType.CONFIG_CHANGED, "settings", actor, role, old, changes), tx=tx)
        if "kill_switch" in changes:
            store.append(_event(EventType.KILL_SWITCH_CHANGED, "settings", actor, role, old, changes), tx=tx)
        if OPERATOR_KEYS - {"kill_switch"} & changes.keys():
            store.append(_event(EventType.AUTONOMY_CHANGED, "settings", actor, role, old, changes), tx=tx)
        if slo_changes:
            recompute_open_incidents(store, config, actor, role, tx)
    if slo_changes or OPERATOR_KEYS & changes.keys():
        _recheck_gates(store, actor, role)
    return current_settings(store)
