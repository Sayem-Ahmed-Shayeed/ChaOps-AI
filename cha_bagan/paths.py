"""Where things live on disk. Used by adapters, the API and the scorecard, never by the core."""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO_ROOT / "config"
DATA_DIR = REPO_ROOT / "data"
VENDOR_DIR = REPO_ROOT / "vendor" / "pset"
ACCEPTANCE_DIR = VENDOR_DIR / "tests" / "acceptance"


def fixtures_dir() -> Path:
    """The fixture set in use. Judge mode points CHA_BAGAN_FIXTURES at a regenerated set."""
    override = os.environ.get("CHA_BAGAN_FIXTURES")
    return Path(override).resolve() if override else REPO_ROOT / "fixtures"
