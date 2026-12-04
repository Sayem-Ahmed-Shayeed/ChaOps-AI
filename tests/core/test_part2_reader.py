"""The Brain's own reader of the Part II files and the platform's loader see the same evidence (ADR 1)."""

from __future__ import annotations

import pytest

from cha_bagan.adapters.fixtures.part2 import load_part2
from cha_bagan.paths import fixtures_dir
from cha_bagan.scorecard.part2_reader import read_scenario

NAMES = [f"scenario-{s}" for s in "IJKLMNOPQ"] + sorted(
    f"variants/{p.stem}" for p in (fixtures_dir() / "advanced" / "variants").glob("*.json"))


@pytest.mark.parametrize("name", NAMES)
def test_the_reader_and_the_loader_agree(name: str) -> None:
    ours = read_scenario(name).evidence
    loaded = load_part2(fixtures_dir() / "advanced" / f"{name}.json", "reader-check").evidence

    def counters(e):
        return sorted((s.name, sorted(s.labels.items()), list(s.values)) for s in e.counters)

    def changes(e):
        return [(c.id, c.source, c.at, repr(sorted(c.data.items(), key=str))) for c in e.changes]

    assert counters(ours) == counters(loaded)
    assert changes(ours) == changes(loaded)
    assert (len(ours.spans), len(ours.logs)) == (len(loaded.spans), len(loaded.logs))
