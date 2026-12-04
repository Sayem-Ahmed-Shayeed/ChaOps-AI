"""A correction about a Part II change event is found again by the change's ID (R14)."""

from __future__ import annotations

from datetime import datetime, timezone

from cha_bagan.core.agent import Correction, relevant_corrections
from cha_bagan.core.models import ChangeEvent, ChangeSource, EvidenceBundle

AT = datetime(2026, 12, 3, 2, 0, tzinfo=timezone.utc)


def _correction(change_ref: str) -> Correction:
    return Correction("COR-0001", "INC-0001", "decline", "owned by SRE", "sumaiya", "sre", AT, change_ref=change_ref)


def _evidence(*change_ids: str) -> EvidenceBundle:
    source = next(iter(ChangeSource))
    return EvidenceBundle("run", changes=[ChangeEvent(c, source, AT, {}) for c in change_ids])


def test_a_correction_about_a_change_event_in_this_run_is_relevant():
    assert [c.id for c in relevant_corrections([_correction("CHG-006")], _evidence("CHG-005", "CHG-006"))] == ["COR-0001"]


def test_a_correction_about_a_change_event_not_in_this_run_is_not():
    assert relevant_corrections([_correction("CHG-006")], _evidence("CHG-005")) == []
