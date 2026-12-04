"""The Part I loader (PLAN.md section 6.1)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from cha_bagan.adapters.clock import ScenarioClock
from cha_bagan.adapters.fixtures.normalise import normalise_attributes, parse_time, service_from_cluster
from cha_bagan.adapters.fixtures.part1 import load_part1
from cha_bagan.core.models import Outcome, Reading
from cha_bagan.paths import fixtures_dir


def test_corrected_scenario_a_loads_completely() -> None:
    loaded = load_part1(fixtures_dir() / "corrected" / "scenario-A.compact.json", run_id="RUN-T1")
    assert loaded.run.reading is Reading.CORRECTED
    assert loaded.run.window_start == datetime(2026, 12, 2, 20, 0, tzinfo=timezone.utc)  # 02:00 BST
    assert len(loaded.requests) == 30000
    assert loaded.rejected == []
    first, last = loaded.requests[0], loaded.requests[-1]
    assert first.id == "REQ-00001" and last.id == "REQ-30000"
    assert first.ts == loaded.run.window_start
    assert last.ts < loaded.run.window_end  # the window end is excluded
    assert len(loaded.evidence.metrics) == 8
    assert len(loaded.evidence.revisions) == 3
    assert all(revision.synced_at is not None for revision in loaded.evidence.revisions if revision.merged_at)
    assert "ledger-service" in loaded.directory
    assert loaded.directory["fx-rates-cache"].edge_path is False


def test_the_original_file_is_the_part1_reading() -> None:
    loaded = load_part1(fixtures_dir() / "scenario-A.compact.json", run_id="RUN-T2")
    assert loaded.run.reading is Reading.PART1
    assert "errata" in loaded.extras  # unknown top-level keys are kept, not dropped


def test_a_bad_record_is_rejected_and_the_rest_still_loads(tmp_path: Path) -> None:
    data = {
        "scenario": "T",
        "title": "bad rows",
        "window": {"start": "2026-12-03T02:00:00+06:00", "end": "2026-12-03T02:05:00+06:00"},
        "request_observations": {
            # The column order differs from the organisers' files on purpose: columns are mapped by name.
            "columns": ["outcome", "timestamp", "attempt_number", "is_canary", "mesh_rejected", "route", "service"],
            "rows": [
                ["success", 0, 1, False, False, "/a", "payments-api"],
                ["exploded", 1, 1, False, False, "/a", "payments-api"],
                ["error", 2, 0, False, False, "/a", "payments-api"],
                ["error", "2026-12-03T02:00:03", 1, False, False, "/a", "payments-api"],
                ["error", 4, 1, "yes", False, "/a", "payments-api"],
            ],
        },
        "metric_series": [{"id": "MET-1", "name": "x", "labels": {}, "value": "many"}],
    }
    path = tmp_path / "scenario-T.compact.json"
    path.write_text(json.dumps(data), encoding="utf-8")

    loaded = load_part1(path, run_id="RUN-T3")
    assert [r.outcome for r in loaded.requests] == [Outcome.SUCCESS]
    assert loaded.requests[0].latency_ms is None
    assert [(r.kind, r.position) for r in loaded.rejected] == [
        ("request", 2),
        ("request", 3),
        ("request", 4),
        ("request", 5),
        ("metric", 1),
    ]
    assert "offset" in loaded.rejected[2].reason


def test_the_scenario_clock_uses_the_decision_time_and_only_moves_forward() -> None:
    loaded = load_part1(fixtures_dir() / "corrected" / "scenario-F.compact.json", run_id="RUN-T4")
    clock = ScenarioClock.for_run(loaded.run)
    assert clock.now() == parse_time(loaded.run.context["decision_time"])
    assert (clock.advance(600) - parse_time(loaded.run.context["decision_time"])).total_seconds() == 600
    with pytest.raises(ValueError):
        clock.advance(-1)


def test_names_are_normalised_once_at_the_edge() -> None:
    assert normalise_attributes({"http.status_code": "503", "Service_Name": "payments-api"}) == {
        "http.response.status_code": 503,
        "service.name": "payments-api",
    }


def test_cluster_names_map_to_services_exactly() -> None:
    assert service_from_cluster("outbound|8080||ledger-service.payments.svc.cluster.local") == "ledger-service"
    assert service_from_cluster("outbound|6379||fx-rates-cache.payments.svc.cluster.local") == "fx-rates-cache"
    assert service_from_cluster(None) is None
