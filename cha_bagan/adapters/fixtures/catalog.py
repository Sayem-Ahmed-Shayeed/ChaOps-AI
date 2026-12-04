"""Which scenario files exist in the fixture set (for GET /api/scenarios and POST /api/runs). Owner: Tomal.

Only ids from this catalogue are ever turned into a path. User input is never joined into a path.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cha_bagan.paths import fixtures_dir


@dataclass(frozen=True)
class ScenarioInfo:
    id: str  # "A", "I", "variants/http2", "R"
    part: str  # "part1", "part2", "variant" or "agentic"
    reading: str | None  # "part1" or "corrected" for Part I files, otherwise None
    title: str | None
    path: str  # relative to the fixture folder


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def list_scenarios(root: Path | None = None) -> list[ScenarioInfo]:
    root = root or fixtures_dir()
    out: list[ScenarioInfo] = []

    for entry in _read_json(root / "index.json").get("scenarios", []):
        file, sid, title = entry.get("file"), entry.get("id"), entry.get("title")
        if not file or not sid:
            continue
        if (root / file).is_file():
            out.append(ScenarioInfo(sid, "part1", "part1", title, file))
        if (root / "corrected" / file).is_file():
            out.append(ScenarioInfo(sid, "part1", "corrected", title, f"corrected/{file}"))

    advanced = _read_json(root / "advanced" / "index.json")
    for entry in advanced.get("scenarios", []):
        file, sid = entry.get("file"), entry.get("id")
        if file and sid and (root / "advanced" / file).is_file():
            out.append(ScenarioInfo(sid, "part2", None, entry.get("title"), f"advanced/{file}"))

    variant_titles = {
        str(v.get("file", "")).rsplit("/", 1)[-1]: v.get("title")
        for v in advanced.get("variants", [])
        if isinstance(v, dict)
    }
    variants_dir = root / "advanced" / "variants"
    if variants_dir.is_dir():
        for path in sorted(variants_dir.glob("*.json")):
            if path.name == "index.json":
                continue
            out.append(
                ScenarioInfo(
                    f"variants/{path.stem}", "variant", None, variant_titles.get(path.name), f"advanced/variants/{path.name}"
                )
            )

    if (root / "agentic" / "llm-faults.json").is_file():
        out.append(ScenarioInfo("R", "agentic", None, "Model output faults", "agentic/llm-faults.json"))
    return out


def find_scenario(scenario_id: str, reading: str | None = None, root: Path | None = None) -> ScenarioInfo | None:
    """The catalogue entry for an id, or None. Part I ids need a reading."""
    for info in list_scenarios(root):
        if info.id == scenario_id and (info.reading is None or info.reading == reading):
            return info
    return None
