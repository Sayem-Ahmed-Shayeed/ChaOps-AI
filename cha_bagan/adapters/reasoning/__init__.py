"""The three adapters behind the Reasoning port (PLAN.md section 8.2). Owner: Muhon.

claude.py  Claude Haiku 5.5 with strict tools
rules.py   deterministic, wraps the Brain's functions. The fallback and what the scorecard runs
fault.py   replays fixtures/agentic/llm-faults.json as raw model output (scenario R)

sardar.py  run_sardar(): the one call the pipeline's Attribute stage makes
texts/     English and Bangla narrative, notifications, "Ask the author" and the incident report
calibration.py  precision, correct abstention and evidence-path validity for the scorecard

The active adapter is chosen in config/agent.yaml (reasoning.adapter) or through PUT /api/settings.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from cha_bagan.core.config import ReasoningConfig
from cha_bagan.core.ports import Reasoning


def make_reasoning(
    config: ReasoningConfig,
    *,
    context_for: Callable[[str], Any] | None = None,
    faults_file: Path | None = None,
    breaker: Any = None,
    bulkhead: Any = None,
    retry_budget: Any = None,
) -> Reasoning:
    """The adapter named by reasoning.adapter in config/agent.yaml: llm, rules or fault."""
    from cha_bagan.paths import fixtures_dir

    if config.adapter == "llm":
        from .claude import ClaudeReasoning

        return ClaudeReasoning(config, breaker=breaker, bulkhead=bulkhead, retry_budget=retry_budget)
    if config.adapter == "fault":
        from .fault import FaultReasoning

        return FaultReasoning(faults_file or fixtures_dir() / "agentic" / "llm-faults.json")
    from .rules import RulesReasoning

    return RulesReasoning(context_for)
