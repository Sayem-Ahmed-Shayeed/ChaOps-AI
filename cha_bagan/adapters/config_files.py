"""Read config/*.yaml into the core's config classes (PLAN.md section 6.2). Owner: Tomal.

A file that is missing, is not valid YAML or fails validation raises ConfigError. The caller
keeps the last good settings and shows the message.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from cha_bagan.core.config import AgentConfig, AppConfig, ConfigError, SloConfig
from cha_bagan.paths import CONFIG_DIR, REPO_ROOT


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


def read_yaml_documents(path: Path, label: str | None = None) -> list[Any]:
    """Every document in a multi-document YAML file (Backstage catalog-info.yaml). Same errors as read_yaml."""
    name = label or path.name
    try:
        return list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
    except FileNotFoundError as exc:
        raise ConfigError(f"{name}: file not found at {path}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"{name}: not valid YAML: {exc}") from exc


def load_slo(path: Path | None = None) -> SloConfig:
    return SloConfig.from_dict(read_yaml(path or CONFIG_DIR / "slo.yaml"))


def load_catalog(path: Path | None = None) -> dict[str, Any]:
    """config/catalog.yaml: which catalog adapter is on and its settings. Read as a plain mapping."""
    return read_yaml(path or CONFIG_DIR / "catalog.yaml")


def load_agent(path: Path | None = None) -> AgentConfig:
    return AgentConfig.from_dict(read_yaml(path or CONFIG_DIR / "agent.yaml"))


def load_app(path: Path | None = None) -> AppConfig:
    return AppConfig.from_dict(read_yaml(path or CONFIG_DIR / "app.yaml"))


def database_path() -> Path:
    """CHA_BAGAN_DB when set, otherwise `database_url` from config/app.yaml."""
    override = os.environ.get("CHA_BAGAN_DB")
    if override:
        return Path(override)
    # A relative path is relative to the repo root; an absolute one replaces it
    return REPO_ROOT / load_app().database_url.removeprefix("sqlite:///")
