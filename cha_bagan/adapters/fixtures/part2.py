"""Loader for the Part II files: fixtures/advanced/scenario-<X>.json and variants/ (after 10 PM). Owner: Tomal.

Format reference: vendor/pset/docs/FIXTURE_FORMAT.md.

TODO(Tomal). Rules from PLAN.md sections 6.1 and 12.1:
- Counters: 4,320 one-minute points per series under the key `values`. A null is a scrape gap.
  Gauges are marked `type: gauge`. Give each series an id (CTR-001).
- OTLP traces and logs: normalise names with normalise.py (`http.status_code`, `Service_Name`,
  numbers that arrive as strings). An orphan CLIENT span is evidence, not an error.
- Change events from four sources (git, gitops, k8s_audit, feature_flag). Give each an id
  (CHG-001) and keep the source's own fields in `data`.
- Alerts may name services that are not in the directory. Keep them as "unknown".
- Envoy cluster series exist only when `context.proxy_stats_matcher` includes them.
  A series that was not collected is "not collected", never zero.
"""

from __future__ import annotations

from pathlib import Path

from cha_bagan.core.models import EvidenceBundle


def load_part2(path: Path | str, run_id: str) -> EvidenceBundle:
    raise NotImplementedError("load_part2: see PLAN.md section 6.1")
