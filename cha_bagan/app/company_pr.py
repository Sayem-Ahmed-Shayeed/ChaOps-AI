"""Propose an approved Git fix to the company's own config repository (GitOps, R11). Owner: Tomal.

Only the worker's own loop calls this, after the fix is committed and outside its transaction, so a
slow or broken remote never holds the database. It does nothing when config/gitops.yaml has no
`remote`. The local fix always stands: a refusal or a failure is one history line with the reason.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from cha_bagan.adapters.clock import WallClock
from cha_bagan.adapters.git_remediation.company import FieldChange, Proposal, Runner, propose, working_copy
from cha_bagan.adapters.git_remediation.gitops import load as load_gitops
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.attribution72h import git_commits
from cha_bagan.core.config import ConfigError
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.models import Attribution
from cha_bagan.core.saga import choose_git_edit, revision_commits

from .change import WORKER
from .decode import from_json

DONE = ("opened", "pushed")


def propose_fix(store: Store, item: dict[str, Any], *, url: str | None = None, git: Runner | None = None,
                gh: Runner | None = None) -> dict[str, Any] | None:
    """After a Git fix is committed: the same change as a branch and pull request on the company's repository.

    Returns what was recorded, or None when there was nothing to do. `url`, `git` and `gh` are for the tests.
    """
    try:
        target = load_gitops()
    except ConfigError:
        return None  # the fix itself already stopped on this file and said why
    if not target.enabled:
        return None
    incident_id, action_id = item["incident_id"], item["action_id"]
    key = f"{item['plan_id']}:{action_id}"
    events = store.incident_events(incident_id)
    executed = next((e for e in reversed(events) if e.event_type is EventType.ACTION_EXECUTED
                     and e.data.get("action_id") == action_id), None)
    change = executed.data.get("git_change") if executed else None
    if not change or change.get("kind") != "pull_request" or not change.get("commit"):
        return None  # only a merged Git fix is proposed
    if any(e.data.get("company_pr_for") == key and (e.data.get("company_pr") or {}).get("status") in DONE
           for e in events):
        return None  # proposed already
    incident = store.incident(incident_id) or {}
    if not incident.get("attribution"):
        return None
    cause = from_json(Attribution, incident["attribution"]).cause
    evidence = store.evidence_bundle(incident["run_id"])
    edit = choose_git_edit(cause, revision_commits(evidence.revisions) or git_commits(evidence.changes))
    expected = {e.field: str(e.to_value) for e in edit.expect}
    changes = [FieldChange(s.field, expected.get(s.field), str(s.to_value)) for s in edit.sets]
    kind, _, name = edit.target.partition("/")
    proposal = propose(
        target, folder=working_copy(store.path.parent, target.remote), incident_id=incident_id, action_id=action_id,
        kind=kind, name=name, changes=changes, summary=_summary(incident, change), url=url, git=git, gh=gh,
    )
    record = proposal.as_record()
    store.append(HistoryEvent(
        event_type=EventType.STATUS_CHANGED, entity_type="incident", entity_id=incident_id, incident_id=incident_id,
        actor=WORKER[0], role=WORKER[1], at=WallClock().now(), note=_note(proposal, target.controller),
        data={"action_id": action_id, "company_pr": record, "company_pr_for": key},
    ))
    return record


def _note(p: Proposal, controller: str) -> str:
    waiting = f"waiting for a person to merge it and for {controller} to sync it"
    again = " (the one from an earlier run)" if p.reused else ""
    if p.status == "opened":
        return (f"Pull request opened on {p.remote}; {waiting}. {p.pull_request}{again}, branch {p.branch}, "
                f"commit {p.commit[:7]}")
    if p.status == "pushed":
        return f"Branch {p.branch} pushed to {p.remote} at {p.commit[:7]}{again}; {waiting}"
    if p.status == "refused":
        return f"Not proposed to {p.remote}: {p.reason}. No commit was made, and the local fix stands"
    return f"Not published to {p.remote}: {p.reason}. The local fix stands"


def _summary(incident: dict[str, Any], change: dict[str, Any]) -> Sequence[tuple[str, str]]:
    """Facts for the pull request's body, as (label, value). The values are data and stay plain text."""
    cause = (incident.get("attribution") or {}).get("cause") or {}
    rate = ((incident.get("indicator") or {}).get("user_visible") or {}).get("error_rate")
    lines = [("Service", incident.get("service")), ("Severity", (incident.get("severity") or {}).get("level"))]
    if isinstance(rate, (int, float)):
        lines.append(("User requests failing", f"{rate:.1%}"))
    if cause:
        lines.append(("Cause", f"{cause.get('object_kind')}/{cause.get('object_name')} {cause.get('field')} changed "
                               f"from {cause.get('previous_value')} to {cause.get('current_value')} in "
                               f"{cause.get('change_event')}"))
    lines += [("Approved in Sardar by", change.get("approved_by")),
              ("Merged in Sardar's local repository as", str(change.get("commit") or "")[:12])]
    return [(label, str(value)) for label, value in lines if value not in (None, "")]
