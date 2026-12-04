"""Calibration numbers: precision, correct abstention, evidence-path validity (R14)."""

from __future__ import annotations

from dataclasses import replace

from cha_bagan.adapters.reasoning.calibration import (
    DECLINE,
    CaseResult,
    Expected,
    calibrate,
    calibration_markdown,
    load_expected,
)
from cha_bagan.core.models import AttributionStatus, EvidenceRefs
from cha_bagan.paths import ACCEPTANCE_DIR

from .conftest import ScriptedReasoning, happy_script


def test_expected_answers_come_from_the_acceptance_files():
    expected = load_expected(ACCEPTANCE_DIR)
    causes = [e for e in expected.values() if e.answer != DECLINE]
    declines = [e for e in expected.values() if e.answer == DECLINE]
    assert causes and declines
    assert any(e.answer["field"] == "trafficPolicy.connectionPool.tcp.maxConnections" for e in causes)


def test_scores_a_right_answer_a_wrong_one_and_an_abstention(ctx_a, run):
    good = run(ctx_a, ScriptedReasoning(happy_script())).attribution
    ids = frozenset(ctx_a.evidence.ids())
    answer = {
        "object": "DestinationRule/ledger-service",
        "field": "trafficPolicy.connectionPool.tcp.maxConnections",
        "previous_value": "200",
        "current_value": "20",
        "change_event": "a41f9c2",
    }
    expected = {
        "X1": Expected("X1", answer),
        "X2": Expected("X2", answer),
        "X3": Expected("X3", DECLINE),
        "X4": Expected("X4", DECLINE),
    }
    wrong = replace(good, cause=replace(good.cause, change_event="7c21e0b"))
    declined = replace(good, status=AttributionStatus.DECLINED, cause=None)
    no_span = replace(good, evidence=EvidenceRefs(metrics=["MET-A4"], logs=["LOG-A1"], spans=[], revisions=["CFG-014"]))
    report = calibrate(
        expected,
        [
            CaseResult("X1", good, ids),
            CaseResult("X2", wrong, ids),
            CaseResult("X3", declined, ids),
            CaseResult("X4", no_span, ids),  # named a cause where it should have declined
            CaseResult("UNSCORED", good, ids),
        ],
    )
    assert (report.precision.hits, report.precision.total) == (1, 3)
    assert (report.abstention.hits, report.abstention.total) == (1, 2)
    assert (report.evidence_path.hits, report.evidence_path.total) == (2, 3)
    assert str(report.precision) == "1 of 3 (33%)"
    assert any("wrong change_event" in d for d in report.details)
    assert any("no span cited" in d for d in report.details)
    md = calibration_markdown(report)
    assert "not probabilities" in md and "1 of 2" in md


def test_invented_evidence_breaks_the_path(ctx_a, run):
    good = run(ctx_a, ScriptedReasoning(happy_script())).attribution
    expected = {"X": Expected("X", DECLINE)}
    report = calibrate(expected, [CaseResult("X", good, frozenset({"MET-A4"}))])
    assert report.evidence_path.hits == 0 and "not in this run" in report.details[-1]


def test_no_cases_is_not_zero_percent():
    report = calibrate({}, [])
    assert report.precision.value is None and str(report.precision) == "no cases"
    assert report.as_dict()["note"].endswith("not a probability")
