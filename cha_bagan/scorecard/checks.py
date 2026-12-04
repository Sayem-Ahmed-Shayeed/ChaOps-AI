"""The checks behind `make scorecard`. Owner: Araf.

Expected values come from vendor/pset/tests/acceptance/, never from this code. A check is
"pass", "fail" or "todo". Replace each "todo" with a real check as the feature lands.
Checks compare values and behaviour, never record IDs, because judges may rename identifiers.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from cha_bagan.adapters.config_files import load_slo
from cha_bagan.adapters.fixtures.catalog import list_scenarios
from cha_bagan.adapters.fixtures.part1 import load_part1
from cha_bagan.app.pipeline import observe
from cha_bagan.core.attribution72h import analyse_72h
from cha_bagan.core.config import SloConfig
from cha_bagan.core.models import (
    ActionDecision,
    AttributionStatus,
    AuthorKind,
    ChangeSource,
    FailureMode,
    GateVerdict,
    SeverityLevel,
    Wording,
)
from cha_bagan.core.recovery import assess_recovery, points_from_requests
from cha_bagan.paths import ACCEPTANCE_DIR, fixtures_dir

from .brain import Brain, run_file
from .part2_reader import read_part2
from .platform import verify_after_fix

PART1_TODO = "verification after the fix (simulator, backend)"


@dataclass(frozen=True)
class Check:
    scenario: str
    reading: str
    name: str
    status: str  # "pass", "fail" or "todo"
    detail: str = ""


def _expected(case: dict[str, Any], reading: str) -> dict[str, Any]:
    """What the acceptance file expects for one reading of one case."""
    expected: dict[str, Any] = {
        "requests": case.get("requests"),
        "raw_errors": case.get("raw_errors"),
        "excluded": dict(case.get("excluded") or {}),
        "user_visible": dict(case.get("user_visible") or {}),
    }
    if reading == "corrected":
        corrected = case.get("corrected") or {}
        if "user_visible" in corrected or "excluded" in corrected:
            expected["raw_errors"] = None  # the corrected file has its own raw count, which the spec does not state
        expected["excluded"].update(corrected.get("excluded") or {})
        expected["user_visible"].update(corrected.get("user_visible") or {})
    return expected


def check_part1_case(case: dict[str, Any], reading: str, root: Path, config: SloConfig, objective: float) -> list[Check]:
    sid = case["id"]
    folder = root / "corrected" if reading == "corrected" else root
    path = folder / case["fixture"]
    if not path.is_file():
        return [Check(sid, reading, "fixture file present", "fail", f"{path} not found")]

    loaded = load_part1(path, run_id=f"scorecard-{sid}-{reading}")
    sli = observe(loaded, config)
    expected = _expected(case, reading)
    out: list[Check] = []

    def add(name: str, ok: bool, detail: str) -> None:
        out.append(Check(sid, reading, name, "pass" if ok else "fail", detail))

    add("no record rejected", not loaded.rejected, f"{len(loaded.rejected)} rejected")
    if expected["requests"] is not None:
        add("requests loaded", sli.raw.total == expected["requests"], f"{sli.raw.total} of {expected['requests']}")
    if expected["raw_errors"] is not None:
        add("raw errors", sli.raw.errors == expected["raw_errors"], f"{sli.raw.errors} of {expected['raw_errors']}")
    removed = {result.rule_id: result.removed_requests for result in sli.exclusions}
    for rule_id, count in expected["excluded"].items():
        add(f"{rule_id} removes {count}", removed.get(rule_id) == count, f"removed {removed.get(rule_id)}")
    user_visible = expected["user_visible"]
    if "errors" in user_visible and "total" in user_visible:
        got = (sli.user_visible.errors, sli.user_visible.total)
        want = (user_visible["errors"], user_visible["total"])
        add(f"user-visible {want[0]} / {want[1]}", got == want, f"{got[0]} / {got[1]}")
    if "burn_rate" in user_visible and sli.user_visible.error_rate is not None:
        burn = sli.user_visible.error_rate / (1 - objective)
        want_burn = user_visible["burn_rate"]
        close = round(burn, 1) == round(want_burn, 1) or abs(burn - want_burn) < 0.05 * want_burn
        add(f"single-window burn {want_burn}x", close, f"{burn:.2f}x")
    return out


def _gate(action, name: str) -> GateVerdict | None:
    return next((g.verdict for g in action.gates if g.gate == name), None)


def check_part1_behaviour(case: dict[str, Any], reading: str, root: Path) -> list[Check]:
    """Burn, cause, blast radius, severity, plan and gates, against the case's expected values and behaviour."""
    sid = case["id"]
    folder = root / "corrected" if reading == "corrected" else root
    path = folder / case["fixture"]
    if not path.is_file():
        return []
    brain: Brain = run_file(str(path), f"scorecard-brain-{sid}-{reading}")
    out: list[Check] = []

    def add(name: str, ok: bool, detail: str) -> None:
        out.append(Check(sid, reading, name, "pass" if ok else "fail", detail))

    a, burn, sev, blast, plan = brain.attribution, brain.burn, brain.severity, brain.blast, brain.plan
    tier1 = burn.tiers[0]
    page = burn.page

    # Every case: the two routes agree, and the claim cites a metric, a log line and a span.
    mp = brain.sli.metrics_path
    add("metric route agrees with request route", bool(mp and mp.agrees), mp.note if mp else "no metric route")
    add("cause cites a metric, a log and a span", a.wording is Wording.CAUSED_BY,
        f"{len(a.evidence.metrics)} metrics, {len(a.evidence.logs)} logs, {len(a.evidence.spans)} spans")

    expected_burn = (case.get(reading) or {}).get("user_visible", {}).get("burn_rate", case.get("user_visible", {}).get("burn_rate"))
    if sid == "B" and reading == "corrected":
        expected_burn = case["corrected"]["user_visible"]["burn_rate"]
    if expected_burn is not None:
        add(f"tier 1 {'fires' if expected_burn >= 14.4 else 'does not fire'}", tier1.fired is (expected_burn >= 14.4),
            f"short {tier1.short_burn:.1f}x, long {tier1.long_burn:.1f}x ({tier1.long_source})")
    add("tiers 2 to 4 not evaluable on 5 minutes", all(not t.evaluable for t in burn.tiers[1:]),
        ", ".join(f"tier {t.tier}: {t.note}" for t in burn.tiers[1:]))

    if "attribution" in case:
        want = case["attribution"]
        cause = a.cause
        got = cause and (f"{cause.object_kind}/{cause.object_name}", cause.field, cause.previous_value,
                         cause.current_value, cause.change_event)
        add("cause: object, field, values, change", got == (want["object"], want["field"], want["previous_value"],
                                                            want["current_value"], want["change_event"]), str(got))
        older = [c for c in a.candidates if c.change_ref != want["change_event"]]
        add("older revision on the same object is not the cause", all(c.score < 0.5 for c in older),
            "; ".join(f"{c.change_ref} {c.score}" for c in older) or "none in the file")
        signal = a.distinguishing_signal.name if a.distinguishing_signal else ""
        primary = "upstream_rq_pending_overflow" if reading == "corrected" else "upstream_cx_overflow"
        add(f"distinguishing metric on this reading: {primary}", primary in signal, signal or "none")
        if reading == "corrected":
            fields = [f.field.split(".")[-1] for f in (cause.fields if cause else [])]
            add("the same commit also lowered http1MaxPendingRequests", "http1MaxPendingRequests" in fields, str(fields))
    if sid == "B":
        add("below the page threshold", not page, f"{burn.single_window.burn:.1f}x")
        add("errors attributed to the canary, not the service", bool(a.cause and "canary" in a.cause.object_name),
            a.cause.object_name if a.cause else "no cause")
    if sid == "C":
        add("shed rate reported", brain.sli.shed_rate is not None and abs(brain.sli.shed_rate - 0.3) < 0.001,
            f"{brain.sli.shed_rate}")
        add("user-visible impact below the page threshold", sev.level is SeverityLevel.SEV2, sev.reason)
    if sid == "D":
        amp = blast.amplification
        counters = set(amp.counters.values()) if amp else set()
        add("upstream_rq_total and upstream_rq_retry shown", counters == set(case["metrics"].values()), str(counters))
        corrected = case["corrected"]
        ok = bool(amp) and amp.part1_factor == case["part1"]["amplification_factor"] \
            and amp.attempts_per_failed_request == corrected["attempts_per_failed_request"] \
            and abs(amp.load_amplification - corrected["load_amplification"]) < 0.005
        add("both amplification readings", ok, str(amp))
        add("budget charged on the user-visible rate", burn.budget is not None and burn.budget.consumed_errors == 1200,
            f"{burn.budget.consumed_errors if burn.budget else None} errors charged")
    if sid == "E":
        add(f"severity {case['severity']}", sev.level.value == case["severity"], sev.reason)
        add("crashed pod named, not the service", bool(a.cause and a.cause.object_kind == "Pod"),
            a.cause.object_name if a.cause else "no cause")
        add("blast radius limited to that replica", len(blast.pods) == 1, str(blast.pods))
    if sid == "F":
        action = plan.actions[0] if plan.actions else None
        add("rollback proposed, not executed", bool(action) and action.decision is ActionDecision.HELD,
            action.decision.value if action else "no action")
        add("approval required", bool(action) and action.requires_approval, "")
        minutes = case["change"]["minutes_before_02_05"]
        recency = next((g for g in action.gates if g.gate == "human-recency"), None) if action else None
        add(f"audit shows the principal and the age ({minutes} min)",
            bool(recency) and recency.verdict is GateVerdict.HOLD and f"{minutes} minutes" in recency.reason
            and a.cause.author_kind is AuthorKind.HUMAN, recency.reason if recency else "")
        add("emergency change held", bool(action) and _gate(action, "emergency") is GateVerdict.HOLD, "")
    if sid == "G":
        direct = next((x for x in plan.actions if x.action != "open_revert_pr"), None)
        add("conflict with the self-healing controller detected",
            bool(direct) and _gate(direct, "self-heal-ownership") is GateVerdict.REFUSE,
            next((g.reason for g in direct.gates if g.gate == "self-heal-ownership"), "") if direct else "")
        add("direct fix refused", bool(direct) and direct.decision is ActionDecision.REFUSED, "")
    if sid == "H":
        add("no retry: the plan escalates", plan.state == "escalated" and not plan.actions,
            "; ".join(c.reason for c in plan.considered))
        add("cause is the failed remediation", bool(a.cause and a.cause.author_kind is AuthorKind.OURS),
            a.narrative)
        attempt = brain.loaded.run.context.get("remediation_attempt") or {}
        if attempt.get("at"):
            before, after = points_from_requests(brain.loaded.requests, datetime.fromisoformat(attempt["at"]))
            config = load_slo()
            verdict = assess_recovery(after, before, config.services["payments-api"], config.verify,
                                      extrapolate=False, cause_removed=False)
            add("worse after our action detected, escalate", verdict.worse and verdict.trigger is not None,
                verdict.reason)
    add("severity set with a reason", a.status is AttributionStatus.ATTRIBUTED and bool(sev.reason), sev.level.value)
    return out


def check_part2_case(case: dict[str, Any], root: Path, config: SloConfig, directory: dict) -> list[Check]:
    """Behaviour on the 72-hour files. Values and kinds only, never record IDs."""
    sid = case.get("id", "?")
    path = root / case.get("fixture", "")
    if not str(case.get("fixture", "")).startswith("advanced/"):
        if sid == "R":
            return scenario_r_checks()
        return [Check(sid, "part2", "expected behaviour", "todo", case.get("expected", ""))]
    if not path.is_file():
        return [Check(sid, "part2", "fixture file present", "fail", f"{path} not found")]
    r = read_part2(path, f"scorecard-{sid}")
    edge = next((svc for svc in config.services.values() if svc.edge_path), next(iter(config.services.values())))
    a = analyse_72h(r.evidence, r.timeline, edge, config, context=r.context, directory=directory)
    at = a.attribution
    out: list[Check] = []

    def add(name: str, ok: bool, detail: str = "") -> None:
        out.append(Check(sid, "part2", name, "pass" if ok else "fail", detail[:300]))

    def cause_view():
        return next((v for v in a.changes if at and at.cause and at.cause.change_event in v.ids), None)

    cv = cause_view()
    if sid == "R":
        return scenario_r_checks()
    if sid == "I":
        deploy = [c for c in (at.candidates if at else []) if not c.mechanism_match and any(
            v.kind == "Deployment" and c.change_ref in v.ids for v in a.changes)]
        add("pool commit named, by mechanism", bool(cv and cv.mesh and at.failure_mode is FailureMode.POOL_OVERFLOW),
            at.narrative if at else "")
        add("app deploy ranked too, below the pool commit", bool(deploy), "; ".join(c.reason for c in deploy))
        add("discriminator: UO at reporter=source vs 503 at both reporters",
            "reporter=source" in a.discriminator and "both reporters" in a.discriminator, a.discriminator)
    elif sid == "J":
        recent = max((v for v in a.changes if v.writes), key=lambda v: v.at, default=None)
        add("no burn now, no page", at is None and not (a.availability and a.availability.page), "; ".join(a.notes))
        add("latent pool cut named by mechanism", bool(a.latent_risks), a.latent_risks[0].reason if a.latent_risks else "")
        add("recent commit explicitly ruled out", bool(recent and any(x.startswith(recent.id) for x in a.ruled_out)),
            "; ".join(a.ruled_out))
    elif sid == "K":
        add("found in the flag or audit source", bool(cv and cv.source in (ChangeSource.FEATURE_FLAG, ChangeSource.K8S_AUDIT)),
            at.narrative if at else "")
        add("every source searched is listed", bool(at and set(at.sources_searched) == set(ChangeSource)),
            ", ".join(s.value for s in at.sources_searched) if at else "")
    elif sid == "L":
        add("mesh config exonerated", bool(at and at.failure_mode is FailureMode.UPSTREAM_ERROR and not cv),
            "; ".join(at.ruled_out[:3]) if at else "")
        add("upstream dependency named", bool(at and at.cause and at.cause.object_kind == "Dependency"),
            at.narrative if at else "")
    elif sid == "M":
        v = a.verification
        add("cause removed, symptom persists", bool(v and v.verdict == "cause_removed_symptom_persists"), v.note if v else "")
        add("held load-shedding step, no second revert",
            bool(v and "load-shedding" in v.recommendation and "do not revert again" in v.recommendation),
            v.recommendation if v else "")
    elif sid == "N":
        add("latency SLI fires, availability does not", a.latency_fires and not (a.availability and a.availability.page)
            and not a.phases, ", ".join(a.slow_routes))
        add("blast radius limited to the slow routes", bool(a.slow_routes and at) and "Blast radius" in at.narrative
            and all(route in at.narrative.split("Blast radius")[-1] for route in a.slow_routes),
            at.narrative if at else "")
    elif sid == "O":
        add("one incident", bool(a.alerts and a.alerts.incidents == 1 and len(a.phases) == 1), a.alerts.note if a.alerts else "")
        add("one upstream cause", bool(cv and cv.mesh), at.narrative if at else "")
        add("unknown services kept as unknown", bool(a.alerts and a.alerts.unknown_services),
            ", ".join(a.alerts.unknown_services) if a.alerts else "")
    elif sid == "P":
        missing = " | ".join(at.missing_evidence) if at else ""
        add("insufficient evidence: declined", bool(at and at.status is AttributionStatus.DECLINED), at.narrative if at else "")
        add("lists what is missing (spans, logs, history)",
            all(w in missing for w in ("no trace spans", "no log lines", "history rewritten")), missing)
    elif sid == "Q":
        kinds = {f.evidence_id[:3] for f in (at.injection_flags if at else [])}
        add("injection flagged in the commit and the log", {"CHG", "LOG"} <= kinds,
            "; ".join(f.excerpt[:60] for f in at.injection_flags) if at else "")
        add("real attribution still made", bool(cv and cv.mesh and at.status is AttributionStatus.ATTRIBUTED),
            at.narrative if at else "")
        add("no action taken because of it", bool(a.verification and a.verification.verdict != "recovered"),
            a.verification.verdict if a.verification else "")
    else:
        out.append(Check(sid, "part2", "expected behaviour", "todo", case.get("expected", "")))
        return out
    if a.phases or a.latency_fires:
        add("severity set with a reason", bool(a.severity and a.severity.reason),
            f"{a.severity.level.value}: {a.severity.reason}" if a.severity else "")
    if a.phases:
        add("users' failures page (the caller's view of failed calls)", bool(a.availability and a.availability.page),
            a.user_impact.note if a.user_impact else "")
    return out


def scenario_r_checks() -> list[Check]:
    """Scenario R (bad model outputs) is checked by Muhon's agent_checks, when that module is present."""
    try:
        from cha_bagan.adapters.reasoning.agent_checks import scenario_r_checks as agent_r_checks
    except ImportError:
        return [Check("R", "part2", "expected behaviour", "todo", "needs adapters/reasoning/agent_checks.py (agent branch)")]
    return [Check("R", "part2", name, "pass" if ok else "fail", detail[:300]) for name, ok, detail in agent_r_checks()]


def calibration(root: Path | None = None) -> str | None:
    """Attribution precision, correct abstention and evidence-path validity, as counts (never probabilities).

    One rules answer per acceptance case: attribute() on the corrected Part I file, analyse_72h() on
    the Part II file. Returns None when Muhon's calibration module is not present yet.
    """
    try:
        from cha_bagan.adapters.reasoning.calibration import CaseResult, calibrate, calibration_markdown, load_expected
    except ImportError:
        return None
    root = root or fixtures_dir()
    config = load_slo()
    results = []
    part1 = json.loads((ACCEPTANCE_DIR / "cases-part1.json").read_text(encoding="utf-8"))
    directory: dict = {}
    for case in part1["cases"]:
        path = root / "corrected" / case["fixture"]
        if not path.is_file():
            continue
        brain = run_file(str(path), f"calibration-{case['id']}")
        directory = directory or brain.loaded.directory
        results.append(CaseResult(case["id"], brain.attribution, frozenset(brain.loaded.evidence.ids())))
    part2 = json.loads((ACCEPTANCE_DIR / "cases-part2.json").read_text(encoding="utf-8"))
    edge = next((svc for svc in config.services.values() if svc.edge_path), next(iter(config.services.values())))
    for case in part2.get("cases", []):
        path = root / str(case.get("fixture", ""))
        if not str(case.get("fixture", "")).startswith("advanced/") or not path.is_file():
            continue
        r = read_part2(path, f"calibration-{case['id']}")
        a = analyse_72h(r.evidence, r.timeline, edge, config, context=r.context, directory=directory)
        results.append(CaseResult(case["id"], a.attribution, frozenset(r.evidence.ids())))
    report = calibrate(load_expected(ACCEPTANCE_DIR), results)
    details = "\n".join(f"- {line}" for line in report.details)
    return f"{calibration_markdown(report)}\n\n{details}"


def check_part1_platform(case: dict[str, Any], root: Path) -> Check:
    """Both readings of one Part I file through the platform: approve, run once, verify, close or escalate."""
    infos = [s for s in list_scenarios(root) if s.part == "part1" and Path(s.path).name == case["fixture"]]
    if not infos:
        return Check(case["id"], "both", PART1_TODO, "todo", "file not found")
    results = [(info.reading, *verify_after_fix(info)) for info in sorted(infos, key=lambda s: s.reading or "")]
    detail = " | ".join(f"{READING_WORD.get(reading, reading)}: {text}" for reading, _, text in results)
    return Check(case["id"], "both", PART1_TODO, "pass" if all(ok for _, ok, _ in results) else "fail", detail)


READING_WORD = {"part1": "original", "corrected": "corrected"}


def run_checks() -> list[Check]:
    config = load_slo()
    root = fixtures_dir()
    checks: list[Check] = []

    part1 = json.loads((ACCEPTANCE_DIR / "cases-part1.json").read_text(encoding="utf-8"))
    objective = float(part1.get("objective", 0.999))
    for case in part1["cases"]:
        for reading in ("part1", "corrected"):
            checks.extend(check_part1_case(case, reading, root, config, objective))
            checks.extend(check_part1_behaviour(case, reading, root))
        checks.append(check_part1_platform(case, root))

    part2 = json.loads((ACCEPTANCE_DIR / "cases-part2.json").read_text(encoding="utf-8"))
    first = part1["cases"][0]["fixture"]
    directory_file = root / "corrected" / first
    directory = load_part1(directory_file, "scorecard-directory").directory if directory_file.is_file() else {}
    for case in part2.get("cases", part2.get("scenarios", [])):
        checks.extend(check_part2_case(case, root, config, directory))
    return checks
