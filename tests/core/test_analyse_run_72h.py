"""The one-call entry point for the pipeline gives the same answer as the scorecard's path."""

from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta, timezone

import pytest

from cha_bagan.core import attribution72h as a72
from cha_bagan.core.models import CounterSeries, Reading, Run
from cha_bagan.paths import fixtures_dir
from cha_bagan.scorecard.part2_reader import read_scenario

from .brain import SLO, run

DIRECTORY = run("A").loaded.directory
NAMES = [f"scenario-{s}" for s in "IJKLMNOPQ"] + sorted(
    f"variants/{p.stem}" for p in (fixtures_dir() / "advanced" / "variants").glob("*.json"))


def as_run(name: str) -> tuple[Run, a72.Analysis72h]:
    r = read_scenario(name)
    loaded = Run(run_id=f"RUN-{name}", scenario="(label only)", title=r.title, reading=Reading.CORRECTED,
                 source_file=f"{name}.json", window_start=r.timeline.start, window_end=r.timeline.now,
                 requests_per_second=None, context=r.context)
    expected = a72.analyse_72h(r.evidence, r.timeline, SLO.services["payments-api"], SLO, context=r.context,
                               directory=DIRECTORY)
    return loaded, expected


@pytest.mark.parametrize("name", NAMES)
def test_same_answer_as_the_verified_path(name: str) -> None:
    loaded, expected = as_run(name)
    got = a72.analyse_run_72h(loaded, read_scenario(name).evidence, SLO, directory=DIRECTORY)
    assert got.now == expected.now
    assert (got.attribution is None) == (expected.attribution is None)
    if got.attribution is not None:
        assert got.attribution.status is expected.attribution.status
        assert got.attribution.cause == expected.attribution.cause
    assert (got.severity and got.severity.level) == (expected.severity and expected.severity.level)
    assert [c.change_ref for c in got.latent_risks] == [c.change_ref for c in expected.latent_risks]


def test_the_step_comes_from_the_window() -> None:
    start = datetime(2026, 11, 29, 20, 5, tzinfo=timezone.utc)
    series = [CounterSeries("CTR-1", "x", {}, "counter", [0.0] * 4320)]
    timeline = a72.timeline_of(start, start + timedelta(hours=72), series)
    assert (timeline.step_seconds, timeline.points, timeline.now) == (60, 4320, start + timedelta(hours=72))
    with pytest.raises(ValueError):
        a72.timeline_of(start, start + timedelta(hours=72), [])
    with pytest.raises(ValueError):
        a72.timeline_of(start, start, series)


def test_the_edge_service_is_chosen_by_its_flag_not_its_name() -> None:
    assert a72.edge_slo(SLO).edge_path
    other = dataclasses.replace(SLO.services["payments-api"], edge_path=False)
    with pytest.raises(ValueError):
        a72.edge_slo(dataclasses.replace(SLO, services={"a": other, "b": other}))
