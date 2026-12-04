"""Where things live on disk. Used by adapters, the API and the scorecard, never by the core."""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO_ROOT / "config"
DATA_DIR = REPO_ROOT / "data"
VENDOR_DIR = REPO_ROOT / "vendor" / "pset"
ACCEPTANCE_DIR = VENDOR_DIR / "tests" / "acceptance"


def dotenv_value(name: str) -> str:
    """The value of one `NAME=value` line in the repo's .env, or "". Nothing else in the file is kept."""
    try:
        lines = (REPO_ROOT / ".env").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for line in lines:
        key, sep, value = line.partition("=")
        if sep and key.strip() == name:
            return value.strip().strip("\"'")
    return ""


def fixtures_dir() -> Path:
    """The fixture set in use. Judge mode points CHA_BAGAN_FIXTURES at a regenerated set."""
    override = os.environ.get("CHA_BAGAN_FIXTURES")
    return Path(override).resolve() if override else REPO_ROOT / "fixtures"
