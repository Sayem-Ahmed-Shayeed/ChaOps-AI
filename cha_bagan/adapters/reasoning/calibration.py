"""Calibration numbers for the scorecard (R14, PLAN.md 10 [N]). Owner: Muhon.

Three counts, always shown as "x of y" next to the rate, never as a probability:

- attribution precision     of the runs where Sardar named a cause, how many named the expected one
                            (object, field, previous value, current value and change event all equal)
- correct-abstention rate   of the runs where the expected answer is "insufficient evidence", how many declined
- evidence-path validity    of the runs where Sardar named a cause, how many cited only evidence that exists
                            in that run and covered the whole path: a metric, a log line and a span

Expected answers come from vendor/pset/tests/acceptance/, never from this code. Comparison is by
values, never by record IDs, so a regenerated data set with renamed IDs still scores.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cha_bagan.core.models import Attribution, AttributionStatus

DECLINE = "decline"
_DECLINE_WORDS = ("insufficient evidence",)
CAUSE_KEYS = ("object", "field", "previous_value", "current_value", "change_event")


@dataclass(frozen=True)
class Expected:
    case_id: str
    answer: dict[str, str] | str  # a cause in acceptance shape, or DECLINE


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    attribution: Attribution | None
    run_evidence_ids: frozenset[str]


@dataclass(frozen=True)
class Rate:
    hits: int
    total: int

    @property
    def value(self) -> float | None:
        return self.hits / self.total if self.total else None

    def __str__(self) -> str:
        if not self.total:
            return "no cases"
        return f"{self.hits} of {self.total} ({self.hits / self.total * 100:.0f}%)"


@dataclass
class CalibrationReport:
    precision: Rate
    abstention: Rate
    evidence_path: Rate
    details: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        def rate(r: Rate) -> dict[str, Any]:
            return {"hits": r.hits, "total": r.total, "rate": r.value, "text": str(r)}

        return {
            "attribution_precision": rate(self.precision),
            "correct_abstention": rate(self.abstention),
            "evidence_path_validity": rate(self.evidence_path),
            "details": list(self.details),
            "note": "counts over the acceptance cases with a stated answer; not a probability",
        }


def load_expected(acceptance_dir: Path) -> dict[str, Expected]:
    """Every acceptance case that states an answer: a cause, or "insufficient evidence"."""
    out: dict[str, Expected] = {}
    for name in ("cases-part1.json", "cases-part2.json"):
        path = acceptance_dir / name
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for case in data.get("cases", data.get("scenarios", [])):
            case_id = str(case.get("id", ""))
            cause = case.get("attribution")
            if isinstance(cause, dict) and all(k in cause for k in CAUSE_KEYS):
                out[case_id] = Expected(case_id, {k: str(cause[k]) for k in CAUSE_KEYS})
                continue
            said = " ".join([str(case.get("expected", "")), *map(str, case.get("expected_behaviour", []))]).lower()
            if any(word in said for word in _DECLINE_WORDS):
                out[case_id] = Expected(case_id, DECLINE)
    return out


def cause_of(attribution: Attribution | None) -> dict[str, str] | None:
    """The attribution in acceptance shape, or None when it names no change."""
    if attribution is None or attribution.status == AttributionStatus.DECLINED or attribution.cause is None:
        return None
    c = attribution.cause
    return {
        "object": f"{c.object_kind}/{c.object_name}",
        "field": c.field,
        "previous_value": str(c.previous_value),
        "current_value": str(c.current_value),
        "change_event": str(c.change_event),
    }


def path_is_valid(attribution: Attribution, run_evidence_ids: Iterable[str]) -> tuple[bool, str]:
    known = set(run_evidence_ids)
    cited = attribution.evidence.all_ids()
    invented = [i for i in cited if i not in known]
    if invented:
        return False, "cites evidence not in this run: " + ", ".join(invented)
    missing = [
        kind
        for kind, ids in (
            ("metric", attribution.evidence.metrics),
            ("log", attribution.evidence.logs),
            ("span", attribution.evidence.spans),
        )
        if not ids
    ]
    if missing:
        return False, "no " + ", ".join(missing) + " cited"
    return True, "metric, log and span cited, all in this run"


def calibrate(expected: dict[str, Expected], results: Iterable[CaseResult]) -> CalibrationReport:
    named = right = should_decline = declined = path_ok = 0
    details: list[str] = []
    for result in results:
        exp = expected.get(result.case_id)
        if exp is None:
            continue  # no stated answer: not scored
        got = cause_of(result.attribution)
        if exp.answer == DECLINE:
            should_decline += 1
            if got is None:
                declined += 1
                details.append(f"{result.case_id}: declined, as expected")
            else:
                details.append(
                    f"{result.case_id}: named {got['object']} {got['field']} but the evidence is insufficient"
                )
        if got is None:
            if exp.answer != DECLINE:
                details.append(f"{result.case_id}: declined, expected {exp.answer['object']} {exp.answer['field']}")
            continue
        named += 1
        if exp.answer != DECLINE:
            wrong = [k for k in CAUSE_KEYS if got[k] != exp.answer[k]]
            if wrong:
                details.append(f"{result.case_id}: wrong {', '.join(wrong)}")
            else:
                right += 1
                details.append(f"{result.case_id}: cause matches")
        ok, why = path_is_valid(result.attribution, result.run_evidence_ids)  # type: ignore[arg-type]
        path_ok += ok
        if not ok:
            details.append(f"{result.case_id}: evidence path invalid, {why}")
    return CalibrationReport(Rate(right, named), Rate(declined, should_decline), Rate(path_ok, named), details)


def calibration_markdown(report: CalibrationReport) -> str:
    return "\n".join(
        [
            "| Measure | Result |",
            "|---|---|",
            f"| Attribution precision | {report.precision} |",
            f"| Correct abstention | {report.abstention} |",
            f"| Evidence-path validity | {report.evidence_path} |",
            "",
            "Counts over the acceptance cases that state an answer. These are not probabilities.",
        ]
    )
