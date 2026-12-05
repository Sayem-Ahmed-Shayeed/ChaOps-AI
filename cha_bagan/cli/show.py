"""Print an incident in the terminal: the same four questions, in the same order, as the web app."""

from __future__ import annotations

import os
import sys
from typing import Any


class Style:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text

    def bold(self, text: str) -> str:
        return self._wrap("1", text)

    def dim(self, text: str) -> str:
        return self._wrap("2", text)

    def red(self, text: str) -> str:
        return self._wrap("31", text)

    def green(self, text: str) -> str:
        return self._wrap("32", text)

    def amber(self, text: str) -> str:
        return self._wrap("33", text)

    def cyan(self, text: str) -> str:
        return self._wrap("36", text)


def style_for(stream: Any = sys.stdout) -> Style:
    enabled = hasattr(stream, "isatty") and stream.isatty() and not os.environ.get("NO_COLOR")
    if enabled and os.name == "nt":
        os.system("")  # turns on colour codes in the Windows console
    return Style(enabled)


def pct(rate: float | None) -> str:
    if rate is None:
        return "n/a"
    return f"{rate * 100:.3f}%" if rate < 0.01 else f"{rate * 100:.1f}%"


def _verdict(s: Style, verdict: str) -> str:
    text = verdict.upper()
    return {"PASS": s.green, "HOLD": s.amber, "REFUSE": s.red}.get(text, s.dim)(f"{text:<6}")


def heading(s: Style, number: int, question: str) -> None:
    print()
    print(s.bold(f"{number}. {question}"))


def users_hurt(s: Style, incident: dict[str, Any]) -> None:
    heading(s, 1, "Are real users hurt?")
    indicator = incident.get("indicator") or {}
    raw, user = indicator.get("raw") or {}, indicator.get("user_visible") or {}
    if indicator.get("no_data"):
        print("   " + s.amber("No user traffic was measured in this window. Sardar does not guess."))
        return
    rate = user.get("error_rate")
    hurt = rate is not None and rate > (incident.get("burn") or {}).get("allowed_error_rate", 0.001)
    answer = s.red("Yes") if hurt else s.green("No, within the objective")
    print(f"   {answer}: {pct(rate)} of user requests failed "
          f"({user.get('errors', 0):,} of {user.get('total', 0):,}), measured at {indicator.get('measured_at')}")
    if raw.get("error_rate") != rate:
        print(f"   The raw number was {pct(raw.get('error_rate'))}. These rules took out what is not a user failure:")
    for rule in indicator.get("exclusions") or []:
        removed = rule.get("removed_requests", 0)
        mark = s.cyan(f"{removed:>6,}") if removed else s.dim(f"{removed:>6,}")
        print(f"     {mark}  {rule.get('rule_id')}  {s.dim(rule.get('explanation', ''))}")
    metrics = indicator.get("metrics_path") or {}
    if metrics.get("note"):
        print("   " + s.dim(f"Cross-check: {metrics['note']}"))


def what_broke(s: Style, incident: dict[str, Any]) -> None:
    heading(s, 2, "What exactly broke?")
    attribution = incident.get("attribution") or {}
    cause = attribution.get("cause")
    if attribution.get("status") == "declined" or not cause:
        print("   " + s.amber("Sardar declines to name a cause: the evidence is not enough."))
        for item in attribution.get("missing_evidence") or []:
            print(f"     - missing: {item}")
        return
    victim = attribution.get("victim_service")
    if victim:
        print(f"   {s.bold(victim)} is the victim, not the cause.")
    print(f"   Cause: {s.bold(cause['object_kind'] + '/' + cause['object_name'])}")
    for field in cause.get("fields") or [cause]:
        print(f"     {field['field']}: {s.red(str(field['previous_value']) + ' -> ' + str(field['current_value']))}")
    who = f"{cause.get('author')} ({cause.get('author_kind')})"
    age = cause.get("age_minutes")
    when = f", {age:g} minutes before" if isinstance(age, (int, float)) else ""
    print(f"     change {s.cyan(str(cause.get('change_event')))} by {who}{when}")
    if cause.get("message"):
        print("     " + s.dim(f'"{cause["message"]}"'))
    wording = attribution.get("wording", "")
    print("   " + s.dim(f"Wording: {wording.replace('_', ' ')}. Found by: {attribution.get('produced_by')}."))
    ruled_out = attribution.get("ruled_out") or []
    if ruled_out:
        print("   Ruled out:")
        for item in ruled_out:
            print(f"     - {item}")


def how_bad(s: Style, incident: dict[str, Any]) -> None:
    heading(s, 3, "How bad is it?")
    severity = incident.get("severity") or {}
    level = str(severity.get("level"))
    paint = s.red if level == "SEV-1" else s.amber if level == "SEV-2" else s.green
    print(f"   {paint(level)}: {severity.get('reason', '')}")
    budget = (incident.get("burn") or {}).get("budget") or {}
    if budget:
        print(f"   Error budget used by this incident: {pct(budget.get('consumed_fraction'))} of the month")
    services = ((incident.get("blast_radius") or {}).get("services")) or []
    if services:
        roles: dict[str, list[str]] = {}
        for item in services:
            roles.setdefault(str(item.get("role")), []).append(str(item.get("service")))
        for role, names in roles.items():
            print(f"     {role.replace('_', ' '):<14} {', '.join(names)}")


def safe_fix(s: Style, incident: dict[str, Any]) -> None:
    heading(s, 4, "What fix is safe?")
    plan = incident.get("plan")
    if not plan:
        attribution = incident.get("attribution") or {}
        if attribution.get("status") == "declined" or not attribution.get("cause"):
            print("   " + s.amber("No fix is proposed without a known cause. A human reviews it with the evidence above."))
        elif incident.get("status") in ("NEEDS_REVIEW", "ATTRIBUTED"):
            print("   " + s.amber("A human must confirm the cause first. Sardar does not plan on an unconfirmed cause."))
        else:
            print("   " + s.dim(f"No plan in this state ({incident.get('status')})."))
        return
    for step in plan.get("considered") or []:
        print(f"   {s.dim('set aside')}  {step['ladder_level']:<20} {s.dim(step.get('reason', ''))}")
    for action in plan.get("actions") or []:
        print()
        print(f"   Proposed: {s.bold(action['ladder_level'])} on {action['target']}  ({action['id']})")
        for change in (action.get("params") or {}).get("set") or []:
            print(f"     set {change['field']} = {s.green(str(change['to_value']))}")
        reversible = (action.get("reversibility") or {}).get("reversible")
        print("     " + s.dim(f"{action.get('idempotency_class')}, {'reversible' if reversible else 'NOT reversible'}, "
                               f"blast radius: {action.get('blast_radius')}"))
        print("     Safety gates (checked by code, not by the AI):")
        for gate in action.get("gates") or []:
            print(f"       {_verdict(s, gate['verdict'])} {gate['gate']:<20} {s.dim(gate.get('reason', ''))}")
        decision = action.get("decision")
        stop = action.get("stopped_at")
        line = f"Decision: {decision}" + (f", stopped at {stop}" if stop else "")
        print("     " + (s.green(line) if decision in ("allowed", "ready") else s.amber(line)))


def incident(s: Style, data: dict[str, Any]) -> None:
    print(s.bold(f"{data['id']}  {data.get('summary', '')}") + s.dim(f"   status {data.get('status')}"))
    users_hurt(s, data)
    what_broke(s, data)
    how_bad(s, data)
    safe_fix(s, data)
    print()
