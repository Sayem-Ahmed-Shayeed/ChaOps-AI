"""Config shapes and their validation (PLAN.md section 6.2). Owner: Araf for the shapes, Tomal for the files.

Standard library only: these classes take plain dicts. Reading the YAML files is the job of
cha_bagan/adapters/config_files.py. A config that fails validation raises ConfigError, and the
caller keeps the last good settings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from dataclasses import field as dfield
from typing import Any

from .models import AutonomyLevel, Reading

_DURATION = re.compile(r"(\d+)\s*([smhd])")
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}

LONG_WINDOW_ASSUMPTIONS = ("rate_held", "clean_before")
BUDGETING_METHODS = ("occurrences", "timeslices")
TIER_ACTIONS = ("page", "ticket")
REASONING_ADAPTERS = ("llm", "rules", "fault")


class ConfigError(ValueError):
    """The settings are not usable. The message says which key to fix."""


def parse_duration(text: str) -> int:
    """'5m' -> 300, '1h' -> 3600, '3d' -> 259200."""
    match = _DURATION.fullmatch(str(text).strip())
    if not match:
        raise ConfigError(f"duration {text!r} is not valid. Use a number and s, m, h or d, for example 30m")
    return int(match.group(1)) * _UNIT_SECONDS[match.group(2)]


def _require(data: dict[str, Any], key: str, where: str) -> Any:
    if not isinstance(data, dict) or key not in data:
        raise ConfigError(f"{where}: missing key {key!r}")
    return data[key]


# --------------------------------------------------------------------------- slo.yaml


@dataclass(frozen=True)
class LatencySlo:
    threshold_ms: float
    objective: float


@dataclass(frozen=True)
class ServiceSlo:
    service: str
    edge_path: bool
    measured_at: str
    objective: float
    window_days: int
    budgeting_method: str
    latency_slo: LatencySlo | None = None
    min_requests_to_page: int = 0

    @property
    def allowed_error_rate(self) -> float:
        return 1 - self.objective


@dataclass(frozen=True)
class ExclusionRule:
    id: str
    enabled: bool
    match: dict[str, Any]
    metric_match: dict[str, str] | None = None


@dataclass(frozen=True)
class BurnTier:
    tier: int
    long: str
    short: str
    factor: float
    action: str

    @property
    def long_seconds(self) -> int:
        return parse_duration(self.long)

    @property
    def short_seconds(self) -> int:
        return parse_duration(self.short)


@dataclass(frozen=True)
class SafetyConfig:
    human_change_hold_minutes: int = 30
    emergency_pattern: str = "^EMERGENCY-"
    bot_authors: tuple[str, ...] = ()
    our_identities: tuple[str, ...] = ()
    max_remediation_attempts: int = 1


@dataclass(frozen=True)
class VerifyConfig:
    window_seconds: int = 300
    hold_seconds: int = 660
    recovered_max_burn: float = 1.0


@dataclass(frozen=True)
class SloConfig:
    reading: Reading
    services: dict[str, ServiceSlo]
    exclusions: tuple[ExclusionRule, ...]
    burn_rate_ladder: tuple[BurnTier, ...]
    long_window_assumption: str
    paths_tolerance: float
    safety: SafetyConfig
    verify: VerifyConfig
    timezone_store: str = "UTC"
    timezone_display: str = "+06:00"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SloConfig:
        if not isinstance(data, dict):
            raise ConfigError("slo: the file must be a mapping")
        try:
            reading = Reading(data.get("reading", "corrected"))
        except ValueError as exc:
            raise ConfigError("slo.reading must be 'corrected' or 'part1'") from exc

        services: dict[str, ServiceSlo] = {}
        for name, raw in _require(data, "services", "slo").items():
            objective = float(_require(raw, "objective", f"slo.services.{name}"))
            if not 0 < objective < 1:
                raise ConfigError(
                    f"slo.services.{name}.objective must be above 0 and below 1. "
                    "An objective of 100% leaves no error budget and is refused"
                )
            method = raw.get("budgeting_method", "occurrences")
            if method not in BUDGETING_METHODS:
                raise ConfigError(f"slo.services.{name}.budgeting_method must be one of {BUDGETING_METHODS}")
            window_days = int(raw.get("window_days", 30))
            if window_days <= 0:
                raise ConfigError(f"slo.services.{name}.window_days must be above 0")
            latency = raw.get("latency_slo")
            services[name] = ServiceSlo(
                service=name,
                edge_path=bool(raw.get("edge_path", False)),
                measured_at=str(raw.get("measured_at", "gateway-edge")),
                objective=objective,
                window_days=window_days,
                budgeting_method=method,
                latency_slo=LatencySlo(float(latency["threshold_ms"]), float(latency["objective"])) if latency else None,
                min_requests_to_page=int(raw.get("min_requests_to_page", 0)),
            )
        if not services:
            raise ConfigError("slo.services must name at least one service")

        exclusions: list[ExclusionRule] = []
        seen: set[str] = set()
        for raw in data.get("exclusions", []) or []:
            rule_id = str(_require(raw, "id", "slo.exclusions"))
            if rule_id in seen:
                raise ConfigError(f"slo.exclusions: rule id {rule_id!r} is used twice")
            seen.add(rule_id)
            match = raw.get("match") or {}
            if not isinstance(match, dict) or not match:
                raise ConfigError(f"slo.exclusions.{rule_id}.match must name at least one request field")
            exclusions.append(
                ExclusionRule(
                    id=rule_id,
                    enabled=bool(raw.get("enabled", True)),
                    match=dict(match),
                    metric_match={str(k): str(v) for k, v in raw["metric_match"].items()}
                    if raw.get("metric_match")
                    else None,
                )
            )

        ladder: list[BurnTier] = []
        for raw in _require(data, "burn_rate_ladder", "slo"):
            tier = BurnTier(
                tier=int(_require(raw, "tier", "slo.burn_rate_ladder")),
                long=str(_require(raw, "long", "slo.burn_rate_ladder")),
                short=str(_require(raw, "short", "slo.burn_rate_ladder")),
                factor=float(_require(raw, "factor", "slo.burn_rate_ladder")),
                action=str(raw.get("action", "page")),
            )
            if tier.factor <= 0:
                raise ConfigError(f"slo.burn_rate_ladder tier {tier.tier}: factor must be above 0")
            if tier.action not in TIER_ACTIONS:
                raise ConfigError(f"slo.burn_rate_ladder tier {tier.tier}: action must be one of {TIER_ACTIONS}")
            if tier.short_seconds >= tier.long_seconds:
                raise ConfigError(f"slo.burn_rate_ladder tier {tier.tier}: the short window must be shorter than the long one")
            ladder.append(tier)
        if not ladder:
            raise ConfigError("slo.burn_rate_ladder must have at least one tier")

        assumption = str(data.get("long_window_assumption", "rate_held"))
        if assumption not in LONG_WINDOW_ASSUMPTIONS:
            raise ConfigError(f"slo.long_window_assumption must be one of {LONG_WINDOW_ASSUMPTIONS}")

        raw_safety = data.get("safety") or {}
        pattern = str(raw_safety.get("emergency_pattern", "^EMERGENCY-"))
        try:
            re.compile(pattern)
        except re.error as exc:
            raise ConfigError(f"slo.safety.emergency_pattern is not a valid regular expression: {exc}") from exc
        safety = SafetyConfig(
            human_change_hold_minutes=int(raw_safety.get("human_change_hold_minutes", 30)),
            emergency_pattern=pattern,
            bot_authors=tuple(raw_safety.get("bot_authors", []) or []),
            our_identities=tuple(raw_safety.get("our_identities", []) or []),
            max_remediation_attempts=int(raw_safety.get("max_remediation_attempts", 1)),
        )

        raw_verify = data.get("verify") or {}
        verify = VerifyConfig(
            window_seconds=int(raw_verify.get("window_seconds", 300)),
            hold_seconds=int(raw_verify.get("hold_seconds", 660)),
            recovered_max_burn=float(raw_verify.get("recovered_max_burn", 1.0)),
        )

        tz = data.get("timezone") or {}
        return cls(
            reading=reading,
            services=services,
            exclusions=tuple(exclusions),
            burn_rate_ladder=tuple(ladder),
            long_window_assumption=assumption,
            paths_tolerance=float(data.get("paths_tolerance", 0.001)),
            safety=safety,
            verify=verify,
            timezone_store=str(tz.get("store", "UTC")),
            timezone_display=str(tz.get("display", "+06:00")),
        )


# --------------------------------------------------------------------------- agent.yaml


@dataclass(frozen=True)
class ReasoningConfig:
    adapter: str = "rules"
    provider: str = "anthropic"
    model: str = "claude-haiku-5-5"
    timeout_seconds: int = 30


@dataclass(frozen=True)
class AutonomyConfig:
    default: AutonomyLevel = AutonomyLevel.L1
    per_action: dict[str, AutonomyLevel] = dfield(default_factory=dict)
    kill_switch: bool = False

    def level_for(self, action: str) -> AutonomyLevel:
        """The level that applies to one action. The kill switch forces L0 for everything."""
        if self.kill_switch:
            return AutonomyLevel.L0
        return self.per_action.get(action, self.default)


@dataclass(frozen=True)
class ToolsConfig:
    read: tuple[str, ...] = ()
    propose: tuple[str, ...] = ()
    write: tuple[str, ...] = ()

    @property
    def allowlist(self) -> frozenset[str]:
        return frozenset((*self.read, *self.propose, *self.write))


@dataclass(frozen=True)
class Budgets:
    max_agent_steps: int = 12
    max_tool_calls: int = 30
    max_tokens: int = 60000
    max_wall_clock_seconds: int = 300
    max_identical_plans: int = 2
    max_actions_per_hour: int = 3


@dataclass(frozen=True)
class ApprovalsConfig:
    timeout_minutes: int = 10
    on_timeout: str = "escalate"  # an approval that times out never approves itself


@dataclass(frozen=True)
class AgentConfig:
    reasoning: ReasoningConfig
    autonomy: AutonomyConfig
    tools: ToolsConfig
    budgets: Budgets
    approvals: ApprovalsConfig

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentConfig:
        if not isinstance(data, dict):
            raise ConfigError("agent: the file must be a mapping")
        raw_reasoning = data.get("reasoning") or {}
        adapter = str(raw_reasoning.get("adapter", "rules"))
        if adapter not in REASONING_ADAPTERS:
            raise ConfigError(f"agent.reasoning.adapter must be one of {REASONING_ADAPTERS}")
        llm = raw_reasoning.get("llm") or {}
        reasoning = ReasoningConfig(
            adapter=adapter,
            provider=str(llm.get("provider", "anthropic")),
            model=str(llm.get("model", "claude-haiku-5-5")),
            timeout_seconds=int(llm.get("timeout_seconds", 30)),
        )

        raw_autonomy = data.get("autonomy") or {}
        autonomy = AutonomyConfig(
            default=_level(raw_autonomy.get("default", "L1"), "agent.autonomy.default"),
            per_action={
                str(action): _level(level, f"agent.autonomy.per_action.{action}")
                for action, level in (raw_autonomy.get("per_action") or {}).items()
            },
            kill_switch=bool(raw_autonomy.get("kill_switch", False)),
        )

        raw_tools = data.get("tools") or {}
        tools = ToolsConfig(
            read=tuple(raw_tools.get("read", []) or []),
            propose=tuple(raw_tools.get("propose", []) or []),
            write=tuple(raw_tools.get("write", []) or []),
        )

        raw_budgets = data.get("budgets") or {}
        defaults = Budgets()
        budgets = Budgets(
            **{name: int(raw_budgets.get(name, getattr(defaults, name))) for name in Budgets.__dataclass_fields__}
        )
        for name in Budgets.__dataclass_fields__:
            if getattr(budgets, name) <= 0:
                raise ConfigError(f"agent.budgets.{name} must be above 0")

        raw_approvals = data.get("approvals") or {}
        approvals = ApprovalsConfig(
            timeout_minutes=int(raw_approvals.get("timeout_minutes", 10)),
            on_timeout=str(raw_approvals.get("on_timeout", "escalate")),
        )
        if approvals.on_timeout != "escalate":
            raise ConfigError("agent.approvals.on_timeout must be 'escalate'. A timed-out approval never approves itself")
        return cls(reasoning=reasoning, autonomy=autonomy, tools=tools, budgets=budgets, approvals=approvals)


def _level(value: Any, where: str) -> AutonomyLevel:
    try:
        return AutonomyLevel(str(value))
    except ValueError as exc:
        raise ConfigError(f"{where}: {value!r} is not an autonomy level. Use L0, L1, L2 or L3") from exc


# --------------------------------------------------------------------------- app.yaml


@dataclass(frozen=True)
class AppConfig:
    adapters: dict[str, str]
    database_url: str = "sqlite:///./data/platform.db"
    simulator: dict[str, Any] = dfield(default_factory=dict)
    language: str = "en"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        if not isinstance(data, dict):
            raise ConfigError("app: the file must be a mapping")
        language = str(data.get("language", "en"))
        if language not in ("en", "bn"):
            raise ConfigError("app.language must be 'en' or 'bn'")
        return cls(
            adapters={str(k): str(v) for k, v in (data.get("adapters") or {}).items()},
            database_url=str(data.get("database_url", "sqlite:///./data/platform.db")),
            simulator=dict(data.get("simulator") or {}),
            language=language,
        )
