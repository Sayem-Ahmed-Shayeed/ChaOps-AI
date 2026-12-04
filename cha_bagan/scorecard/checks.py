"""The checks behind `make scorecard`. Owner: Araf.

Expected values come from vendor/pset/tests/acceptance/, never from this code. A check is
"pass", "fail" or "todo". Replace each "todo" with a real check as the feature lands.
Checks compare values and behaviour, never record IDs, because judges may rename identifiers.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cha_bagan.adapters.config_files import load_slo
from cha_bagan.adapters.fixtures.part1 import load_part1
from cha_bagan.app.pipeline import observe
from cha_bagan.core.config import SloConfig
from cha_bagan.paths import ACCEPTANCE_DIR, fixtures_dir

PART1_TODO = "burn tiers, cause, blast radius, plan, gates, verification"


@dataclass(frozen=True)
class Check:
    scenario: str
    reading: str
    name: str
    status: str  # "pass", "fail" or "todo"
    detail: str = ""


def _expected(case: dict[str, Any], reading: str) -> dict[str, Any]:
    """What the acceptance file expects for one reading of one case."""
    expected: dict[str, Any] = {
        "requests": case.get("requests"),
        "raw_errors": case.get("raw_errors"),
        "excluded": dict(case.get("excluded") or {}),
        "user_visible": dict(case.get("user_visible") or {}),
    }
    if reading == "corrected":
        corrected = case.get("corrected") or {}
        if "user_visible" in corrected or "excluded" in corrected:
            expected["raw_errors"] = None  # the corrected file has its own raw count, which the spec does not state
        expected["excluded"].update(corrected.get("excluded") or {})
        expected["user_visible"].update(corrected.get("user_visible") or {})
    return expected


def check_part1_case(case: dict[str, Any], reading: str, root: Path, config: SloConfig, objective: float) -> list[Check]:
    sid = case["id"]
    folder = root / "corrected" if reading == "corrected" else root
    path = folder / case["fixture"]
    if not path.is_file():
        return [Check(sid, reading, "fixture file present", "fail", f"{path} not found")]

    loaded = load_part1(path, run_id=f"scorecard-{sid}-{reading}")
    sli = observe(loaded, config)
    expected = _expected(case, reading)
    out: list[Check] = []

    def add(name: str, ok: bool, detail: str) -> None:
        out.append(Check(sid, reading, name, "pass" if ok else "fail", detail))

    add("no record rejected", not loaded.rejected, f"{len(loaded.rejected)} rejected")
    if expected["requests"] is not None:
        add("requests loaded", sli.raw.total == expected["requests"], f"{sli.raw.total} of {expected['requests']}")
    if expected["raw_errors"] is not None:
        add("raw errors", sli.raw.errors == expected["raw_errors"], f"{sli.raw.errors} of {expected['raw_errors']}")
    removed = {result.rule_id: result.removed_requests for result in sli.exclusions}
    for rule_id, count in expected["excluded"].items():
        add(f"{rule_id} removes {count}", removed.get(rule_id) == count, f"removed {removed.get(rule_id)}")
    user_visible = expected["user_visible"]
    if "errors" in user_visible and "total" in user_visible:
        got = (sli.user_visible.errors, sli.user_visible.total)
        want = (user_visible["errors"], user_visible["total"])
        add(f"user-visible {want[0]} / {want[1]}", got == want, f"{got[0]} / {got[1]}")
    if "burn_rate" in user_visible and sli.user_visible.error_rate is not None:
        burn = sli.user_visible.error_rate / (1 - objective)
        want_burn = user_visible["burn_rate"]
        close = round(burn, 1) == round(want_burn, 1) or abs(burn - want_burn) < 0.05 * want_burn
        add(f"single-window burn {want_burn}x", close, f"{burn:.2f}x")
    return out


def run_checks() -> list[Check]:
    config = load_slo()
    root = fixtures_dir()
    checks: list[Check] = []

    part1 = json.loads((ACCEPTANCE_DIR / "cases-part1.json").read_text(encoding="utf-8"))
    objective = float(part1.get("objective", 0.999))
    for case in part1["cases"]:
        for reading in ("part1", "corrected"):
            checks.extend(check_part1_case(case, reading, root, config, objective))
        checks.append(Check(case["id"], "both", PART1_TODO, "todo", "; ".join(case.get("expected_behaviour", []))))

    part2 = json.loads((ACCEPTANCE_DIR / "cases-part2.json").read_text(encoding="utf-8"))
    for case in part2.get("cases", part2.get("scenarios", [])):
        checks.append(Check(case.get("id", "?"), "part2", "expected behaviour", "todo", case.get("expected", "")))
    return checks
