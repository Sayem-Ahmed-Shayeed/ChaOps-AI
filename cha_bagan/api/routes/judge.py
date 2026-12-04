"""Judge mode (signature move 5): any seed, every check again.

POST /judge/seed regenerates the whole fixture set with the organisers' own generator
(vendor/pset/tools/make_fixtures.py --seed N) and runs `python -m cha_bagan.scorecard --json` on it in a
separate process, with CHA_BAGAN_FIXTURES pointing at the new set. Nothing in this process changes: the
platform keeps reading the shipped fixtures. A lock runs one seed at a time, and only the newest few
sets are kept on disk. Owner: Tomal (written by Sayem while the team was on hold).
"""

from __future__ import annotations

import filecmp
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from cha_bagan.paths import DATA_DIR, REPO_ROOT, VENDOR_DIR, fixtures_dir

from ..errors import ApiError

router = APIRouter(tags=["judge"])

GENERATOR = VENDOR_DIR / "tools" / "make_fixtures.py"
JUDGE_DIR = DATA_DIR / "judge"
KEEP = 3
TIMEOUT_S = 180

_lock = threading.Lock()


class SeedRequest(BaseModel):
    seed: int = Field(ge=0, le=2**31 - 1)


def _generate(seed: int) -> Path:
    out = JUDGE_DIR / f"seed-{seed}"
    if (out / "index.json").is_file():
        return out
    shutil.rmtree(out, ignore_errors=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sys.executable, str(GENERATOR), "--seed", str(seed), "--out", str(out)],
        check=True, capture_output=True, timeout=TIMEOUT_S, cwd=REPO_ROOT,
    )
    return out


def _prune(keep: Path) -> None:
    sets = sorted(JUDGE_DIR.glob("seed-*"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in [s for s in sets if s != keep][KEEP - 1 :]:
        shutil.rmtree(old, ignore_errors=True)


def _differs(new: Path, shipped: Path) -> dict[str, int]:
    files = [p for p in new.rglob("*.json") if p.is_file()]
    changed = sum(
        1 for p in files
        if not (shipped / p.relative_to(new)).is_file() or not filecmp.cmp(p, shipped / p.relative_to(new), shallow=False)
    )
    return {"files": len(files), "changed": changed}


def _scorecard(root: Path) -> dict[str, Any]:
    env = os.environ | {"CHA_BAGAN_FIXTURES": str(root)}
    done = subprocess.run(
        [sys.executable, "-m", "cha_bagan.scorecard", "--json"],
        capture_output=True, text=True, timeout=TIMEOUT_S, cwd=REPO_ROOT, env=env,
    )
    try:
        return json.loads(done.stdout)
    except json.JSONDecodeError:
        raise ApiError(500, "SCORECARD_FAILED", "The scorecard did not finish on this seed", done.stderr[-500:]) from None


@router.post("/judge/seed")
def judge_seed(body: SeedRequest) -> dict[str, Any]:
    if not _lock.acquire(blocking=False):
        raise ApiError(409, "JUDGE_BUSY", "Another seed is being checked", "Wait for it to finish, then try again")
    try:
        started = time.monotonic()
        try:
            root = _generate(body.seed)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            detail = (getattr(e, "stderr", b"") or b"")[-500:].decode(errors="replace")
            raise ApiError(500, "GENERATOR_FAILED", "The organisers' generator failed on this seed", detail) from None
        _prune(root)
        generated_s = time.monotonic() - started
        card = _scorecard(root)
        totals = card.get("totals", {})
        return {
            "seed": body.seed,
            "data": _differs(root, fixtures_dir()),
            "totals": {status: totals.get(status, 0) for status in ("pass", "fail", "todo")},
            "failed": [c for c in card.get("checks", []) if c.get("status") == "fail"],
            "seconds": {"generate": round(generated_s, 1), "total": round(time.monotonic() - started, 1)},
        }
    finally:
        _lock.release()
