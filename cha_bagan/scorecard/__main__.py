"""Run with:  make scorecard   (python -m cha_bagan.scorecard [--json])

Exit code 1 when any check fails. "todo" checks do not fail the run.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import asdict

from .checks import calibration, run_checks


def main() -> int:
    parser = argparse.ArgumentParser(description="Check every scenario against the expected answers.")
    parser.add_argument("--json", action="store_true", help="print the checks as JSON")
    args = parser.parse_args()

    checks = run_checks()
    totals = Counter(check.status for check in checks)
    if args.json:
        print(json.dumps({"totals": dict(totals), "checks": [asdict(check) for check in checks]}, indent=2))
    else:
        for check in checks:
            if check.status == "todo":
                continue
            print(f"{check.status.upper():4}  {check.scenario:<2} {check.reading:<9} {check.name}  ({check.detail})")
        todo_scenarios = sorted({check.scenario for check in checks if check.status == "todo"})
        print(f"\nTODO  {totals['todo']} checks not built yet, for scenarios: {' '.join(todo_scenarios)}")
        table = calibration()
        if table:
            print(f"\nCalibration of the rules answers\n\n{table}")
        print(f"\n{totals['pass']} passed, {totals['fail']} failed, {totals['todo']} to do")
    return 1 if totals["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
