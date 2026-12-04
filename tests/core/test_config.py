"""The config files load, and bad settings are refused (PLAN.md section 6.2)."""

from __future__ import annotations

import copy

import pytest

from cha_bagan.adapters.config_files import load_agent, load_app, load_slo, read_yaml
from cha_bagan.core.config import AgentConfig, ConfigError, SloConfig, parse_duration
from cha_bagan.core.models import AutonomyLevel, Reading
from cha_bagan.paths import CONFIG_DIR


def test_the_three_config_files_load() -> None:
    slo = load_slo()
    assert slo.reading is Reading.CORRECTED
    assert slo.services["payments-api"].objective == 0.999
    assert [rule.id for rule in slo.exclusions] == ["canary-route", "mesh-local-rate-limit", "retried-attempt"]
    assert [(tier.tier, tier.factor, tier.action) for tier in slo.burn_rate_ladder] == [
        (1, 14.4, "page"),
        (2, 6.0, "page"),
        (3, 3.0, "ticket"),
        (4, 1.0, "ticket"),
    ]
    assert slo.safety.human_change_hold_minutes == 30

    agent = load_agent()
    assert agent.budgets.max_agent_steps == 12
    assert "apply_simulated_action" in agent.tools.allowlist

    app = load_app()
    assert app.adapters["remediation"] == "simulator"


def test_durations() -> None:
    assert parse_duration("5m") == 300
    assert parse_duration("1h") == 3600
    assert parse_duration("3d") == 259200
    with pytest.raises(ConfigError):
        parse_duration("soon")


def test_an_objective_of_100_percent_is_refused() -> None:
    raw = copy.deepcopy(read_yaml(CONFIG_DIR / "slo.yaml"))
    raw["services"]["payments-api"]["objective"] = 1.0
    with pytest.raises(ConfigError, match="objective"):
        SloConfig.from_dict(raw)


def test_an_empty_exclusion_match_is_refused() -> None:
    raw = copy.deepcopy(read_yaml(CONFIG_DIR / "slo.yaml"))
    raw["exclusions"][0]["match"] = {}
    with pytest.raises(ConfigError, match="match"):
        SloConfig.from_dict(raw)


def test_an_unknown_autonomy_level_is_refused() -> None:
    raw = copy.deepcopy(read_yaml(CONFIG_DIR / "agent.yaml"))
    raw["autonomy"]["per_action"]["roll_back"] = "L9"
    with pytest.raises(ConfigError, match="L9"):
        AgentConfig.from_dict(raw)


def test_the_kill_switch_forces_every_action_to_l0() -> None:
    raw = copy.deepcopy(read_yaml(CONFIG_DIR / "agent.yaml"))
    assert AgentConfig.from_dict(raw).autonomy.level_for("retry_with_backoff") is AutonomyLevel.L3
    raw["autonomy"]["kill_switch"] = True
    assert AgentConfig.from_dict(raw).autonomy.level_for("retry_with_backoff") is AutonomyLevel.L0
