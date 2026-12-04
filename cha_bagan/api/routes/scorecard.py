"""The scorecard (signature move 6): every scenario checked against the organisers' expected answers.

It runs the same checks as `make scorecard`. They read only the fixtures, the acceptance cases and
config/slo.yaml, so the result is kept in memory until `refresh=true` runs them again. One run takes
about 20 s, and a lock stops two runs at once. Owner: Tomal (written by Sayem while the team was on hold).
"""

from __future__ import annotations

import threading
import time
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter

from cha_bagan.scorecard.checks import run_checks

router = APIRouter(tags=["scorecard"])

_lock = threading.Lock()
_last: dict[str, Any] | None = None


def _run() -> dict[str, Any]:
    started = time.monotonic()
    checks = run_checks()
    totals = Counter(check.status for check in checks)
    return {
        "totals": {status: totals.get(status, 0) for status in ("pass", "fail", "todo")},
        "checks": [asdict(check) for check in checks],
        "ran_at": datetime.now(UTC).isoformat(),
        "seconds": round(time.monotonic() - started, 1),
    }


@router.get("/scorecard")
def scorecard(refresh: bool = False) -> dict[str, Any]:
    global _last
    with _lock:
        if _last is None or refresh:
            _last = _run()
        return _last
