"""R11: a fix through Git as a saga, the edit it makes, and the sync windows that hold it."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cha_bagan.core.attribution72h import git_commits
from cha_bagan.core.attribution72h import plan_inputs as a72_plan_inputs
from cha_bagan.core.gates import window_span
from cha_bagan.core.models import FieldSet
from cha_bagan.core.saga import (
    GitEdit,
    branch_for,
    choose_git_edit,
    field_problem,
    git_fix_saga,
    read_field,
    revision_commits,
    run_saga,
    set_field,
)

from .brain import run
from .test_plan_72h import NAMES, analyse, named

PATH = "destinationrules/ledger-service.yaml"
DOC = """apiVersion: networking.istio.io/v1
kind: DestinationRule
metadata:
  name: ledger-service  # owned by TEAM-LEDGER
spec:
  host: ledger-service.payments.svc.cluster.local
  trafficPolicy:
    connectionPool:
      tcp:
        maxConnections: 20 # hotfix a41f9c2
      http:
        http1MaxPendingRequests: "10"
"""
MAX = "trafficPolicy.connectionPool.tcp.maxConnections"
PENDING = "trafficPolicy.connectionPool.http.http1MaxPendingRequests"


class FakeGit:
    """A repo with main, branches as pull requests, CI and a controller that syncs a revision."""

    def __init__(self, files: dict[str, str], ci_failure: str | None = None, sync_fails: bool = False) -> None:
        self.commits: list[dict[str, str]] = [dict(files)]  # main's history; the index is the SHA
        self.branches: dict[str, dict[str, str]] = {}
        self.opened: list[str] = []
        self.ci_failure, self.sync_fails = ci_failure, sync_fails
        self.synced: str | None = None

    def head(self) -> str:
        return str(len(self.commits) - 1)

    def read(self, path: str) -> str:
        return self.commits[-1][path]

    def open_pr(self, branch: str, path: str, content: str, message: str) -> str:
        if branch not in self.branches:
            self.opened.append(branch)
            self.branches[branch] = self.commits[-1] | {path: content}
        return branch

    def close_pr(self, branch: str) -> None:
        self.branches.pop(branch, None)

    def ci(self, branch: str) -> str | None:
        return self.ci_failure

    def merge(self, branch: str) -> str:
        self.commits.append(dict(self.branches.pop(branch)))
        return self.head()

    def revert(self, commit: str, message: str) -> str:
        i = int(commit)
        self.commits.append(dict(self.commits[i - 1]))
        return self.head()

    def sync(self, revision: str) -> None:
        if self.sync_fails and revision == self.head():
            raise RuntimeError("controller: sync timed out")
        self.synced = revision

    def human_edit(self, path: str, field: str, value: str) -> None:
        self.commits.append(self.commits[-1] | {path: set_field(self.read(path), field, value)})


FIELD_EDIT = GitEdit("field", "DestinationRule/ledger-service", PATH, [FieldSet(MAX, "200")], [FieldSet(MAX, "20")],
                     "set maxConnections = 200 only", "a41f9c2", ["f3e8d21"])


def saga(repo: FakeGit, edit: GitEdit = FIELD_EDIT, key: str = "INC-1:act-1", **kw):
    log: list[tuple[str, str]] = []
    state: dict[str, str] = kw.pop("state", {})
    result = run_saga(git_fix_saga(repo, edit, key, state), record=lambda k, s, _d: log.append((k, s)), **kw)
    return result, log, state


# --------------------------------------------------------------------------- one field, nothing else


def test_set_field_changes_one_value_and_keeps_every_other_line() -> None:
    out = set_field(DOC, MAX, "200")
    assert read_field(out, MAX) == "200" and read_field(out, PENDING) == "10"
    changed = [(a, b) for a, b in zip(DOC.split("\n"), out.split("\n")) if a != b]
    assert changed == [("        maxConnections: 20 # hotfix a41f9c2", "        maxConnections: 200 # hotfix a41f9c2")]
    assert read_field(set_field(DOC, PENDING, "1024"), PENDING) == "1024"
    assert '"1024"' in set_field(DOC, PENDING, "1024")  # the quotes stay


def test_a_field_that_is_missing_or_ambiguous_is_never_guessed() -> None:
    assert read_field(DOC, "trafficPolicy.connectionPool.tcp.maxRequests") is None
    with pytest.raises(KeyError):
        set_field(DOC, "trafficPolicy.connectionPool.tcp.maxRequests", "1")
    with pytest.raises(KeyError):
        set_field(DOC + "---\n" + DOC, MAX, "200")


# --------------------------------------------------------------------------- which edit


PLANNED = [n for n in NAMES if named(n)]


@pytest.mark.parametrize("name", PLANNED)
def test_the_edit_undoes_the_cause_and_never_a_later_change(name: str) -> None:
    r, analysis = analyse(name)
    cause = analysis.attribution.cause
    commits = git_commits(r.evidence.changes)
    edit = choose_git_edit(cause, commits)
    own = next((c for c in commits if c.change == cause.change_event), None)
    if own is None:
        assert edit.mode == "refuse"  # a flag or an audit change does not go through Git
        return
    later = [c for c in commits if c.target == edit.target and c.at > own.at]
    restored = {s.field for s in edit.sets}
    if any(restored & set(c.fields) for c in later) or any(set(own.fields) & set(c.fields) for c in later):
        assert edit.mode == "refuse" and "A human decides" in edit.reason
    elif later:
        assert edit.mode == "field" and edit.kept == [c.ref for c in later]
    else:
        assert edit.mode == "revert" and edit.revert_of == own.ref


def test_a_later_emergency_commit_on_the_same_file_is_kept() -> None:
    edits = [(n, choose_git_edit(analyse(n)[1].attribution.cause, git_commits(analyse(n)[0].evidence.changes)))
             for n in PLANNED]
    field = [e for _, e in edits if e.mode == "field"]
    assert field, "at least one file has a later commit on the cause's object"
    for edit in field:
        assert "(emergency)" in edit.reason and edit.kept
        assert all(s.field.endswith("maxConnections") for s in edit.sets)


def test_part1_g_reverts_its_one_commit() -> None:
    g = run("G")
    edit = choose_git_edit(g.attribution.cause, revision_commits(g.loaded.evidence.revisions))
    cause = g.attribution.cause
    assert edit.mode == "revert" and edit.path
    assert {(s.field, s.to_value) for s in edit.sets} == {(f.field, f.previous_value) for f in cause.fields}


# --------------------------------------------------------------------------- the saga


def test_a_fix_through_git_merges_one_field_and_syncs_it() -> None:
    repo = FakeGit({PATH: DOC})
    result, log, state = saga(repo)
    assert result.ok and result.completed == ["open_pr", "ci", "merge", "sync"]
    assert read_field(repo.read(PATH), MAX) == "200"
    assert read_field(repo.read(PATH), PENDING) == "10"  # the later emergency value stays
    assert repo.synced == state["merge"] and state["base"] == "0"


def test_the_same_key_opens_one_pull_request() -> None:
    repo = FakeGit({PATH: DOC})
    steps = git_fix_saga(repo, FIELD_EDIT, "INC-1:act-1")
    steps[0].execute()
    steps[0].execute()
    assert repo.opened == [branch_for("INC-1:act-1")]


def test_red_ci_closes_the_pull_request_and_main_is_untouched() -> None:
    repo = FakeGit({PATH: DOC}, ci_failure="schema check: maxConnections")
    result, log, _ = saga(repo)
    assert result.failed_step == "ci" and "CI failed" in (result.error or "")
    assert result.compensated == ["open_pr"] and not repo.branches
    assert repo.read(PATH) == DOC and repo.synced is None


def test_a_failed_sync_undoes_the_merge_with_a_new_commit_in_reverse_order() -> None:
    repo = FakeGit({PATH: DOC}, sync_fails=True)
    result, log, state = saga(repo)
    assert result.failed_step == "sync"
    assert result.compensated == ["merge", "ci", "open_pr"]
    assert repo.read(PATH) == DOC and len(repo.commits) == 3  # base, merge, revert: history is never rewritten
    assert log[-3:] == [("compensated", "merge"), ("compensated", "ci"), ("compensated", "open_pr")]


def test_a_human_change_while_ci_runs_makes_the_fix_stale_and_it_is_not_merged() -> None:
    repo = FakeGit({PATH: DOC})
    steps = git_fix_saga(repo, FIELD_EDIT, "INC-1:act-1")
    ci = steps[1].execute
    steps[1].execute = lambda: (ci(), repo.human_edit(PATH, MAX, "150"))[0]
    result = run_saga(steps)
    assert result.failed_step == "merge" and "stale" in (result.error or "")
    assert read_field(repo.read(PATH), MAX) == "150" and not repo.branches


def test_a_refused_edit_opens_nothing() -> None:
    repo = FakeGit({PATH: DOC})
    refused = GitEdit("refuse", "DestinationRule/ledger-service", PATH, [], [FieldSet(MAX, "20")], "A human decides")
    result, log, _ = saga(repo, refused)
    assert result.failed_step == "open_pr" and result.error == "A human decides" and not repo.opened


def test_a_resumed_saga_skips_what_ran_and_can_still_undo_it() -> None:
    repo = FakeGit({PATH: DOC}, sync_fails=True)
    state: dict[str, str] = {}
    first = git_fix_saga(repo, FIELD_EDIT, "INC-1:act-1", state)
    for step in first[:3]:
        step.execute()  # the worker stopped after the merge
    result, log, _ = saga(repo, state=state, done_before=["open_pr", "ci", "merge"])
    assert ("executed", "open_pr") not in log and result.failed_step == "sync"
    assert "merge" in result.compensated and repo.read(PATH) == DOC


# --------------------------------------------------------------------------- sync windows

NOW = datetime(2026, 12, 2, 20, 5, tzinfo=UTC)  # 02:05 at +06:00


def test_a_window_with_start_and_end_is_read_as_given() -> None:
    span = window_span({"start": "2026-12-02T19:00:00+00:00", "end": "2026-12-02T22:00:00+00:00"}, NOW)
    assert span and span[0] <= NOW < span[1]


def test_a_daily_cron_window_is_placed_around_now() -> None:
    span = window_span({"schedule": "0 19 * * *", "duration": "3h"}, NOW)
    assert span == (datetime(2026, 12, 2, 19, tzinfo=UTC), datetime(2026, 12, 2, 22, tzinfo=UTC))
    assert window_span({"schedule": "0 21 * * *", "duration": "30m"}, NOW)[0].day == 1  # yesterday's, already over


def test_an_unknown_time_zone_is_never_guessed() -> None:
    assert window_span({"schedule": "0 1 * * *", "duration": "3h", "timezone": "Nowhere/Atlantis"}, NOW) is None


# --------------------------------------------------------------------------- a controller that undoes a fix made outside Git


def test_a_fix_the_controller_put_back_is_not_a_removed_cause() -> None:
    hits = []
    for name in PLANNED:
        _, analysis = analyse(name)
        cause = analysis.attribution.cause
        view = next((v for v in analysis.changes if cause.change_event in v.ids), None)
        if view is not None and view.reapplied:
            hits.append(name)
            v = analysis.verification
            assert v.verdict == "cause_present" and "put the fix in Git" in v.recommendation
            assert "corrected the drift" in v.note
            assert not a72_plan_inputs(analysis)  # so no load-shedding step: the cause is back, roll it back
    assert hits, "at least one file has a controller re-applying the cause after a fix"


def test_a_controller_that_reconciles_on_an_interval_heals_unless_it_says_not() -> None:
    from cha_bagan.core.ladder import owned_by_self_heal

    assert owned_by_self_heal([{"name": "flux", "path": "infra/mesh", "interval": "10m"}], "infra/mesh")
    assert not owned_by_self_heal([{"name": "argocd", "path": "infra/mesh", "self_heal": False}], "infra/mesh")
    assert not owned_by_self_heal([{"name": "flux", "path": "infra/mesh", "interval": "10m", "self_heal": False}],
                                  "infra/mesh")
    assert not owned_by_self_heal([{"name": "flux", "path": "infra/other", "interval": "10m"}], "infra/mesh")


# --------------------------------------------------------------------------- a retry budget through Git (cause already removed)


def test_a_missing_key_is_added_under_its_parent_and_nothing_else_moves() -> None:
    out = set_field(DOC, "trafficPolicy.connectionPool.http.maxRetries", "40", create=True)
    assert read_field(out, "trafficPolicy.connectionPool.http.maxRetries") == "40"
    assert out.replace("        maxRetries: 40\n", "", 1) == DOC
    deeper = set_field(DOC, "trafficPolicy.outlierDetection.consecutive5xxErrors", "5", create=True)
    assert read_field(deeper, "trafficPolicy.outlierDetection.consecutive5xxErrors") == "5"
    assert read_field(deeper, MAX) == "20" and read_field(deeper, PENDING) == "10"
    with pytest.raises(KeyError):
        set_field(DOC, "trafficPolicy.connectionPool.http.maxRetries", "40")  # not without create
    with pytest.raises(KeyError):
        set_field(DOC, "nothing.like.this", "1", create=True)


def test_under_a_self_healing_controller_the_retry_budget_also_goes_through_git() -> None:
    from cha_bagan.core.gates import GateContext, evaluate_gates, known_values
    from cha_bagan.core.ladder import propose_plan
    from cha_bagan.core.models import ActionDecision
    from cha_bagan.core.saga import git_edit_for_action

    from .brain import SLO
    from .test_plan_72h import AUTONOMY

    name = next(n for n in PLANNED if a72_plan_inputs(analyse(n)[1]))
    r, analysis = analyse(name)
    controllers = [{"name": "argocd", "path": "infra/mesh", "self_heal": True}]
    world = {"controllers": controllers, "repository": "infra/mesh"} | a72_plan_inputs(analysis)
    plan = propose_plan("INC-T", analysis.attribution, None, world)
    direct, git = plan.actions
    assert (direct.action, git.action) == ("apply_simulated_action", "open_revert_pr")
    assert git.params == direct.params and not git.params.revert_of

    cause = analysis.attribution.cause
    good, bad = known_values(cause)
    ctx = GateContext(now=r.timeline.now, safety=SLO.safety, autonomy=AUTONOMY, cause=cause, controllers=controllers,
                      known_good_values=good, known_bad_values=bad, repository="infra/mesh")
    assert evaluate_gates(direct, ctx).decision is ActionDecision.REFUSED  # the controller would revert it
    assert evaluate_gates(git, ctx).decision is ActionDecision.HELD

    edit = git_edit_for_action(git, cause, git_commits(r.evidence.changes))
    assert edit.mode == "field" and edit.sets == git.params.set and not edit.expect
    repo = FakeGit({edit.path: DOC})
    result, _, _ = saga(repo, edit)
    assert result.ok
    field = git.params.set[0]
    assert read_field(repo.read(edit.path), field.field) == field.to_value
    assert read_field(repo.read(edit.path), MAX) == "20"  # the retry budget changes nothing else


def test_without_a_self_healing_controller_the_retry_budget_stays_one_direct_step() -> None:
    from cha_bagan.core.ladder import propose_plan

    name = next(n for n in PLANNED if a72_plan_inputs(analyse(n)[1]))
    _, analysis = analyse(name)
    world = {"controllers": [{"name": "argocd", "path": "infra/mesh", "self_heal": False}],
             "repository": "infra/mesh"} | a72_plan_inputs(analysis)
    [action] = propose_plan("INC-T", analysis.attribution, None, world).actions
    assert action.action == "apply_simulated_action"


# --------------------------------------------------------------------------- fields inside lists (Tomal, 10:18 PM)

VS = """kind: VirtualService
spec:
  hosts:
  - ledger-service
  http:
  - match:
    - uri:
        prefix: /v1
    retries:
      attempts: 3
    timeout: 3s
  - route:
    - destination:
        host: ledger-service
    retries:
      attempts: 5
"""
SUBSETS = """spec:
  host: ledger
  subsets:
    - name: stable
      labels:
        version: v1
    - name: canary
      labels:
        version: v2
"""


def test_a_list_item_is_reached_by_its_position() -> None:
    assert read_field(VS, "http[0].retries.attempts") == "3"
    assert read_field(VS, "http[1].retries.attempts") == "5"
    assert read_field(VS, "http[0].match[0].uri.prefix") == "/v1"
    out = set_field(VS, "http[1].retries.attempts", "2")
    assert read_field(out, "http[1].retries.attempts") == "2" and read_field(out, "http[0].retries.attempts") == "3"
    assert sum(a != b for a, b in zip(VS.split("\n"), out.split("\n"))) == 1


def test_a_list_item_with_a_name_is_reached_by_it() -> None:
    assert read_field(SUBSETS, "subsets[canary].labels.version") == "v2"
    assert read_field(SUBSETS, "subsets[0].labels.version") == "v1"
    out = set_field(SUBSETS, "subsets[canary].labels.version", "v3")
    assert read_field(out, "subsets[stable].labels.version") == "v1" and read_field(out, "subsets[canary].labels.version") == "v3"


def test_a_field_in_more_than_one_item_is_never_guessed() -> None:
    assert field_problem(VS, "retries.attempts") == "retries.attempts is in the file more than once"
    assert field_problem(VS, "http[1].retries.attempts") is None


def test_a_field_the_edit_cannot_address_is_not_called_a_human_change() -> None:
    repo = FakeGit({PATH: VS})
    edit = GitEdit("field", "VirtualService/ledger", PATH, [FieldSet("retries.attempts", "2")],
                   [FieldSet("retries.attempts", "5")], "set attempts = 2 only")
    result, _, _ = saga(repo, edit)
    assert result.failed_step == "open_pr" and not repo.opened
    assert "more than once" in (result.error or "") and "A human edits the file" in (result.error or "")
    assert "someone changed it" not in (result.error or "")
