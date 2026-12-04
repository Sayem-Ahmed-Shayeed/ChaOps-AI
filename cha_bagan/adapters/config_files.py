"""Read config/*.yaml into the core's config classes (PLAN.md section 6.2). Owner: Tomal.

A file that is missing, is not valid YAML or fails validation raises ConfigError. The caller
keeps the last good settings and shows the message.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from cha_bagan.core.config import AgentConfig, AppConfig, ConfigError, SloConfig
from cha_bagan.paths import CONFIG_DIR


def read_yaml(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"{path.name}: file not found at {path}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path.name}: not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name}: the file must be a mapping of keys to values")
    return data


def load_slo(path: Path | None = None) -> SloConfig:
    return SloConfig.from_dict(read_yaml(path or CONFIG_DIR / "slo.yaml"))


def load_agent(path: Path | None = None) -> AgentConfig:
    return AgentConfig.from_dict(read_yaml(path or CONFIG_DIR / "agent.yaml"))


def load_app(path: Path | None = None) -> AppConfig:
    return AppConfig.from_dict(read_yaml(path or CONFIG_DIR / "app.yaml"))
