"""Verification after the fix, through the platform itself (statement R5, R6, R12; PLAN.md 9.2 and 9.3).

Each Part I file is loaded into a throwaway database and analysed by the worker with the rules adapter.
Then a human approves the first held action, submits it twice with the same key, and the worker runs it.
The check holds the platform to the same rules for every file, never to an answer per scenario:

- nothing runs before a human approves it, and a refused action cannot be run at all;
- an approved action runs exactly once, however often it is submitted;
- after it runs there is a verification, labelled simulated;
- a recovery can be closed by a human, with the budget it used. A fix that did not recover escalates
  and is never retried;
- without a runnable fix the incident stops in a human state, with its history readable.
Owner: Araf (written by Sayem while the team was away).
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from cha_bagan.adapters.fixtures.catalog import ScenarioInfo
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app import commands
from cha_bagan.app.runs import start_run
from cha_bagan.app.settings import save_settings
from cha_bagan.worker.jobs import process_next_action, process_next_job

HUMAN = ("scorecard.sre", "sre")
HUMAN_STATES = {"ATTRIBUTED", "NEEDS_REVIEW", "AWAITING_APPROVAL", "ESCALATED"}


def _events(store: Store, incident_id: str) -> list[str]:
    return [e.event_type.value for e in store.incident_events(incident_id)]


def _ran(events: list[str]) -> int:
    return events.count("action_executed") + events.count("action_failed")


def verify_after_fix(info: ScenarioInfo) -> tuple[bool, str]:
    """(ok, what happened) for one scenario file."""
    with tempfile.TemporaryDirectory(prefix="scorecard-platform-") as folder:
        store = Store(Path(folder) / "platform.db")
        save_settings(store, {"reasoning_adapter": "rules"}, "scorecard", "platform_engineer")
        run_id = start_run(store, info)
        process_next_job(store)
        ids = store.incident_ids(run_id)
        if not ids:
            return True, "no incident opened, so there is nothing to fix"
        incident_id = ids[0]
        incident = store.incident(incident_id) or {}
        problems: list[str] = []
        if _ran(_events(store, incident_id)):
            problems.append("an action ran before any human approved it")

        plan: dict[str, Any] = incident.get("plan") or {}
        actions = plan.get("actions") or []
        for action in [a for a in actions if a.get("decision") == "refused"]:
            try:
                commands.check_runnable(store, incident_id, action, *HUMAN)
                problems.append(f"the refused {action['action']} could be run")
            except commands.Refused:
                pass

        held = next((a for a in actions if a.get("decision") == "held"), None)
        if held is None or incident.get("status") != "AWAITING_APPROVAL":
            status = incident.get("status")
            if status not in HUMAN_STATES:
                problems.append(f"no runnable fix, yet the incident is {status}")
            if not _events(store, incident_id):
                problems.append("the history cannot be read")
            note = f"no fix to approve: the incident stops at {status}, history readable"
            return not problems, "; ".join(problems) or note

        commands.decide_approval(
            store, incident_id, plan["id"], held["id"], "approve", held["action_hash"], "scorecard check", *HUMAN
        )
        for _ in range(2):  # the same submission twice: one effect
            commands.request_action(store, incident_id, plan["id"], held["id"], held["idempotency_key"], *HUMAN)
        while process_next_action(store):
            pass

        incident = store.incident(incident_id) or {}
        events = _events(store, incident_id)
        verification = incident.get("verification") or {}
        steps = [f"held {held['action']} approved by a human, sent twice"]
        if _ran(events) != 1:
            problems.append(f"it ran {_ran(events)} times, not once")
        else:
            steps.append("ran once")
        if not verification:
            problems.append("no verification after it ran")
        elif not verification.get("simulated"):
            problems.append("the verification is not labelled simulated")

        if verification.get("recovered"):
            steps.append("verified (simulated): recovered")
            commands.close(store, incident_id, "recovered, checked by the scorecard", *HUMAN)
            closed = store.incident(incident_id) or {}
            if closed.get("status") != "RESOLVED" or not closed.get("closure"):
                problems.append("a verified recovery could not be closed")
            else:
                used = closed["closure"].get("budget_consumed_fraction")
                steps.append("closed by a human" + (f", budget used {used:.1%}" if used is not None else ""))
        elif verification:
            steps.append("verified (simulated): did not recover")
            if incident.get("status") != "ESCALATED":
                problems.append(f"a fix that did not recover left the incident {incident.get('status')}")
            else:
                steps.append("escalated, no retry")
        return not problems, "; ".join(problems) or ", ".join(steps)
