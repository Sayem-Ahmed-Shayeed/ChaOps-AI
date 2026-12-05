"""Where things live on disk. Used by adapters, the API and the scorecard, never by the core.

Two layouts:
- A checkout of the repo (make api, make worker, the tests): everything is in the repo, as before.
- An installed copy (`uv tool install ...`, then the `sardar` command): the data the product ships
  (fixtures, the organisers' generator and acceptance cases) is read from `cha_bagan/_bundled/`,
  the built web app from `cha_bagan/cli/webapp/`, and everything the user owns or writes (config/, prompts/, .env, data/)
  is in SARDAR_HOME, by default ~/.sardar. `sardar` fills SARDAR_HOME from the bundle on first run.
"""

from __future__ import annotations

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
_CHECKOUT = PACKAGE_DIR.parent
BUNDLED_DIR = PACKAGE_DIR / "_bundled"

# Installed when the package has its bundle and there is no repo around it
INSTALLED = not (_CHECKOUT / "config").is_dir() and BUNDLED_DIR.is_dir()

# What the product ships, read-only: fixtures/, vendor/, web/dist
SHIPPED_DIR = BUNDLED_DIR if INSTALLED else _CHECKOUT

# The working folder: config/, prompts/, .env and data/. The repo root in a checkout.
REPO_ROOT = Path(os.environ.get("SARDAR_HOME") or Path.home() / ".sardar") if INSTALLED else _CHECKOUT

CONFIG_DIR = REPO_ROOT / "config"
DATA_DIR = REPO_ROOT / "data"
VENDOR_DIR = SHIPPED_DIR / "vendor" / "pset"
ACCEPTANCE_DIR = VENDOR_DIR / "tests" / "acceptance"
# The built web app for `sardar up`: a fresh `npm run build` in the repo, else the copy in the package
_FRESH_WEB = _CHECKOUT / "web" / "dist"
WEB_DIST_DIR = _FRESH_WEB if (_FRESH_WEB / "index.html").is_file() else PACKAGE_DIR / "cli" / "webapp"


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
    return Path(override).resolve() if override else SHIPPED_DIR / "fixtures"
