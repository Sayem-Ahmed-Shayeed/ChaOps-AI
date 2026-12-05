"""Publish a fix's Git change to GitHub after the fix is committed (R11): a commit, or the real pull request.

Only the worker's own loop calls this, outside the fix's transaction. A GitHub problem never undoes
the fix: it is recorded on the incident, and the local repository stays the record.
"""

from __future__ import annotations

from typing import Any

from cha_bagan.adapters.clock import WallClock
from cha_bagan.adapters.git_remediation.github import GitHubError, configured
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.events import EventType, HistoryEvent

from .change import WORKER
from .git_fix import publish


def publish_fix(store: Store, item: dict[str, Any]) -> None:
    """After a fix is committed: push its Git change to GitHub (and open the pull request), then record it.

    Runs outside the fix's transaction. Does nothing when no GitHub repository is set, and never raises.
    """
    slug = configured()
    if slug is None:
        return
    incident_id, action_id = item["incident_id"], item["action_id"]
    key = f"{item['plan_id']}:{action_id}"
    events = store.incident_events(incident_id)
    executed = next((e for e in reversed(events) if e.event_type is EventType.ACTION_EXECUTED
                     and e.data.get("action_id") == action_id), None)
    change = executed.data.get("git_change") if executed else None
    if not change or not change.get("commit") or any(e.data.get("github_for") == key for e in events):
        return  # nothing in Git, or published already
    title = f"{incident_id}: {change['what'] or 'fix'} on {change['target']}"
    body = _pull_request_body(store.incident(incident_id) or {}, change, executed)
    try:
        out = publish(slug, store, incident_id, change, title, body)
        note = f"Published to GitHub: {out.get('pull_request') or out['commit_url']}"
    except GitHubError as exc:
        out = {"error": str(exc)}
        note = f"Not published to GitHub: {exc}. The change is in the local repository"
    store.append(HistoryEvent(
        event_type=EventType.STATUS_CHANGED, entity_type="incident", entity_id=incident_id, incident_id=incident_id,
        actor=WORKER[0], role=WORKER[1], at=WallClock().now(), note=note,
        data={"action_id": action_id, "github": out, "github_for": key},
    ))


def _pull_request_body(incident: dict[str, Any], change: dict[str, Any], executed: HistoryEvent) -> str:
    who = change.get("approved_by") or executed.data.get("requested_by")
    cause = (incident.get("attribution") or {}).get("cause") or {}
    rate = ((incident.get("indicator") or {}).get("user_visible") or {}).get("error_rate")
    lines = [
        f"**{incident.get('id')}**, {incident.get('service')}, {(incident.get('severity') or {}).get('level')}: "
        + (f"{rate:.1%} of user requests failing." if isinstance(rate, (int, float)) else "users affected."),
        "",
        f"**Cause:** `{cause.get('object_kind')}/{cause.get('object_name')}` `{cause.get('field')}` changed from "
        f"`{cause.get('previous_value')}` to `{cause.get('current_value')}` in `{cause.get('change_event')}`.",
        f"**Fix:** {executed.note}.",
        f"**Approved in Sardar by:** {who}. **Run by:** {executed.data.get('requested_by') or who}.",
        "**CI:** the changed file parses and holds no value that cannot work (checked by Sardar).",
        "",
        "The same change on a live cluster:",
        "",
        f"```\n{change.get('kubectl') or 'not expressible as one kubectl patch'}\n```",
        "",
        "Opened by Sardar, the ChaOps-AI incident commander. The cluster in this demo is simulated.",
    ]
    return "\n".join(lines)
