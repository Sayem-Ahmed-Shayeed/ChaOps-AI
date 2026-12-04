"""Loading a scenario as a new run (the Collect stage on fixture data). Owner: Tomal."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

from cha_bagan.adapters.fixtures.catalog import ScenarioInfo
from cha_bagan.adapters.fixtures.part1 import load_part1
from cha_bagan.adapters.fixtures.part2 import load_part2
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.paths import fixtures_dir


def start_run(store: Store, info: ScenarioInfo) -> str:
    """Store the file as a new run and queue its analysis, in one transaction."""
    load = load_part1 if info.part == "part1" else load_part2
    loaded = load(fixtures_dir() / info.path, run_id="")
    loaded.run = replace(loaded.run, source_file=info.path)
    with store.transaction() as tx:
        run_id = store.save_run(loaded, tx=tx)
        store.enqueue_job("analysis", run_id, at=datetime.now(timezone.utc), tx=tx)
    return run_id
