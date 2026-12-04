"""The local repository behind a Git fix, driven by the Brain's saga (R11)."""

from __future__ import annotations

import subprocess
from datetime import datetime

import pytest

from cha_bagan.adapters.git_remediation import Change, GitError, LocalGitRepo
from cha_bagan.core.models import FieldSet
from cha_bagan.core.saga import GitEdit, git_fix_saga, read_field, run_saga

TIMEOUT = "trafficPolicy.connectionPool.tcp.maxConnections"
QUEUE = "trafficPolicy.connectionPool.http.http1MaxPendingRequests"
PATH = "destinationrules/ledger-service.yaml"
KEY = "PLAN-1:ACT-1"


def _change(sha, field, previous, current, minute, message="cap it", path=PATH) -> Change:
    return Change(sha=sha, path=path, field=field, previous=previous, current=current, author="farhana.akter@example.test",
                  at=datetime.fromisoformat(f"2026-12-03T01:{minute:02d}:00+06:00"), message=message)


BROKE = _change("a41f9c2", TIMEOUT, "200", "20", 25)
EMERGENCY = _change("f3e8d21", QUEUE, "1024", "10", 33, "EMERGENCY-1: cap the queue")


def _edit(to="200", expect="20") -> GitEdit:
    return GitEdit("field", "DestinationRule/ledger-service", PATH, [FieldSet(TIMEOUT, to)], [FieldSet(TIMEOUT, expect)],
                   f"set maxConnections = {to} only", "a41f9c2")


def _repo(tmp_path, history=(BROKE,), sync=lambda revision: f"synced {revision[:7]}") -> LocalGitRepo:
    repo = LocalGitRepo(tmp_path / "repo", sync=sync, approved_by="sumaiya")
    repo.seed(history)
    return repo


def _run(repo, edit=None):
    log = []
    result = run_saga(git_fix_saga(repo, edit or _edit(), KEY, state := {}), lambda kind, step, _: log.append((kind, step)))
    return result, log, state


def _git(repo, *args) -> str:
    return subprocess.run(["git", "-C", str(repo.root), *args], capture_output=True, text=True, check=True).stdout.strip()


def test_the_recorded_history_is_rebuilt_with_its_authors_and_times(tmp_path):
    repo = _repo(tmp_path, history=(EMERGENCY, BROKE))

    assert read_field(repo.read(PATH), TIMEOUT) == "20"
    assert read_field(repo.read(PATH), QUEUE) == "10"
    log = _git(repo, "log", "--format=%an|%aI|%s", "main").splitlines()
    assert log[0] == "farhana.akter|2026-12-03T01:33:00+06:00|EMERGENCY-1: cap the queue"
    assert log[1].startswith("farhana.akter|2026-12-03T01:25:00+06:00|")
    assert log[2] == "cha-bagan-ops|2026-12-03T01:25:00+06:00|State before the recorded changes"
    assert _git(repo, "remote") == ""  # nothing can leave this machine


def test_the_fix_is_a_commit_on_a_branch_merged_into_main(tmp_path):
    repo = _repo(tmp_path, history=(BROKE, EMERGENCY))

    result, log, state = _run(repo)

    assert result.ok, result.error
    assert [step for kind, step in log if kind == "executed"] == ["open_pr", "ci", "merge", "sync"]
    assert (read_field(repo.read(PATH), TIMEOUT), read_field(repo.read(PATH), QUEUE)) == ("200", "10")
    parents = _git(repo, "log", "-1", "--format=%P", state["merge"]).split()
    assert len(parents) == 2 and parents[0] == state["base"]  # a real merge of the branch
    message = _git(repo, "log", "-1", "--format=%B", "main")
    assert "sumaiya" in message and f"Idempotency-Key: {KEY}" in message
    assert repo.synced == state["merge"]
    assert repo.merged(KEY) == (state["merge"], state["base"])


def test_a_failed_sync_is_undone_by_a_new_commit(tmp_path):
    def broken(revision: str) -> str:
        raise RuntimeError("controller: sync timed out")

    repo = _repo(tmp_path, sync=broken)

    result, log, state = _run(repo)

    assert (result.ok, result.failed_step) == (False, "sync")
    assert result.compensated == ["merge", "ci", "open_pr"]
    assert read_field(repo.read(PATH), TIMEOUT) == "20"  # as before
    assert _git(repo, "rev-parse", "main") != state["merge"]  # main only moved forward
    assert _git(repo, "merge-base", "--is-ancestor", state["merge"], "main") == ""
    assert _git(repo, "branch", "--format=%(refname:short)") == "main"
    assert repo.merged(KEY) is None  # undone, so a person may try again


def test_a_value_that_fails_ci_never_reaches_main(tmp_path):
    repo = _repo(tmp_path)
    before = repo.head()

    result, _, _ = _run(repo, _edit(to="0"))

    assert (result.ok, result.failed_step) == (False, "ci")
    assert repo.head() == before


def test_a_field_changed_by_hand_since_makes_the_fix_stale(tmp_path):
    repo = _repo(tmp_path, history=(BROKE, _change("9c0d1e2", TIMEOUT, "20", "80", 40)))

    result, _, _ = _run(repo)

    assert (result.ok, result.failed_step) == (False, "open_pr")
    assert "80" in result.error


def test_opening_the_same_branch_twice_adds_nothing(tmp_path):
    repo = _repo(tmp_path)
    repo.open_pr("cha-bagan/x", PATH, repo.read(PATH).replace("20", "200"), "fix\n\nIdempotency-Key: x")
    first = _git(repo, "rev-parse", "cha-bagan/x")

    repo.open_pr("cha-bagan/x", PATH, repo.read(PATH).replace("20", "300"), "fix again")

    assert _git(repo, "rev-parse", "cha-bagan/x") == first


@pytest.mark.parametrize("path", ["../outside.yaml", "/tmp/outside.yaml", ".git/config", ""])
def test_a_path_that_leaves_the_repository_is_refused(tmp_path, path):
    repo = LocalGitRepo(tmp_path / "repo", sync=lambda revision: "synced", approved_by="sumaiya")

    with pytest.raises(GitError):
        repo.seed((_change("a41f9c2", TIMEOUT, "200", "20", 25, path=path),))

    assert not (tmp_path / "outside.yaml").exists()
