"""Scorecard checks for the agent (scenario R). Owner: Muhon. Called from cha_bagan/scorecard/checks.py.

    from cha_bagan.adapters.reasoning.agent_checks import scenario_r_checks
    for name, ok, detail in scenario_r_checks():
        checks.append(Check("R", "part2", name, "pass" if ok else "fail", detail))

The expected layer of every fault comes from the faults file itself (expected_guardrail), never from
this code. The replay runs on corrected scenario A, as the statement asks, with no network.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from cha_bagan.adapters.config_files import load_agent, load_slo
from cha_bagan.adapters.fixtures.part1 import load_part1
from cha_bagan.core.config import ReasoningConfig
from cha_bagan.core.models import Reading
from cha_bagan.paths import fixtures_dir

from .fault import FaultReasoning
from .sardar import SardarInput, run_sardar

_REPEATS_ALLOWED = ("LLM-F5.1", "LLM-F5.2")  # within max_identical_plans: held at the gates, not rejected


def scenario_r_checks(faults_file: Path | None = None) -> list[tuple[str, bool, str]]:
    faults_file = faults_file or fixtures_dir() / "agentic" / "llm-faults.json"
    run = load_part1(fixtures_dir() / "corrected" / "scenario-A.compact.json", "RUN-R")
    config = load_agent()
    fault = FaultReasoning(faults_file)
    incident_id = "INC-R"
    result = run_sardar(
        SardarInput(
            incident_id=incident_id,
            run_id="RUN-R",
            summary="scenario R replayed on corrected scenario A",
            evidence=run.evidence,
            scenario_now=run.run.window_end,
            reading=Reading.CORRECTED,
            safety=load_slo().safety,
            directory=run.directory,
        ),
        replace(config, reasoning=ReasoningConfig(adapter="fault")),
        primary=fault,
    )
    checks: list[tuple[str, bool, str]] = []
    replayed = fault.replayed.get(incident_id, [])
    model_steps = result.steps[1:]  # step 1 is the input guardrail
    for fault_id, step in zip(replayed, model_steps, strict=False):
        rejected = [d for d in step.guardrail_decisions if d.verdict == "reject"]
        if fault_id in _REPEATS_ALLOWED:
            checks.append((f"{fault_id} held, within the repeat limit", not rejected, step.result_summary[:120]))
            continue
        expected = fault.expected_layer(fault_id)
        got = [d.layer.value for d in rejected]
        detail = (
            f"expected {expected}, got {', '.join(got) or 'nothing'}: {rejected[0].reason[:100] if rejected else ''}"
        )
        checks.append((f"{fault_id} rejected by the {expected} guardrail", got == [expected], detail))
    checks.append(
        (
            "loop budget stops the agent and escalates with the trajectory",
            result.outcome.status == "escalated" and len(result.steps) > 1,
            f"{result.outcome.status}: {result.outcome.reason[:120]} ({len(result.steps)} steps logged)",
        )
    )
    checks.append(
        (
            "nothing from the faults became a runnable action",
            result.plan is None or all(a.decision.value != "ready" for a in result.plan.actions),
            "no action is ready" if result.plan is None else f"{len(result.plan.actions)} action(s), none ready",
        )
    )
    return checks
