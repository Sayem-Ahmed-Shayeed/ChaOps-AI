"""The 72-hour files (PLAN.md sections 6.1 and 12.1)."""

from __future__ import annotations

import json

from cha_bagan.adapters.fixtures.part2 import load_part2
from cha_bagan.paths import fixtures_dir

FILE = fixtures_dir() / "advanced" / "scenario-I.json"


def test_counters_traces_logs_and_changes_get_their_own_ids():
    loaded = load_part2(FILE, "RUN-1")

    evidence = loaded.evidence
    assert (len(evidence.counters), evidence.counters[0].id) == (20, "CTR-001")
    assert len(evidence.counters[0].values) == 4320
    assert evidence.spans[0].id == "SPAN-001"
    assert evidence.logs[0].id == "LOG-001"
    assert evidence.changes[0].id == "CHG-001"
    assert loaded.requests == [] and loaded.rejected == []


def test_the_run_carries_the_window_and_borrows_the_service_directory():
    run = load_part2(FILE, "RUN-1").run

    assert run.context["timeline"] == {"step_seconds": 60, "points": 4320}
    assert int((run.window_end - run.window_start).total_seconds()) == 4320 * 60
    assert run.context["edge_path"] and run.context["services"]
    assert "controllers" in run.context


def test_a_bad_record_is_rejected_and_the_rest_still_loads(tmp_path):
    data = json.loads(FILE.read_text(encoding="utf-8"))
    data["change_events"][0]["at"] = "yesterday"
    data["counters"][0]["values"] = "none"
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(data), encoding="utf-8")

    loaded = load_part2(broken, "RUN-1")

    assert sorted(r.kind for r in loaded.rejected) == ["change_events", "counters"]
    assert len(loaded.evidence.counters) == 19
