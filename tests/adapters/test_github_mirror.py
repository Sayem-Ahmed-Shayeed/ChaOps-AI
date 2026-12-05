"""Publishing to GitHub (R11) is guarded by a circuit breaker, like every other call that leaves the machine."""

from __future__ import annotations

import subprocess

import pytest

from cha_bagan.adapters.git_remediation import github
from cha_bagan.adapters.resilience import breaker_for


@pytest.fixture
def mirror(tmp_path, monkeypatch):
    monkeypatch.setattr(github.shutil, "which", lambda name: "/usr/bin/gh")
    return github.GitHubMirror("someone/config", tmp_path, "scratch-INC-0001")


def test_after_three_failures_in_a_row_github_is_not_called_until_the_cool_down(mirror, monkeypatch):
    calls = []

    def offline(args, **kwargs):
        calls.append(args)
        raise subprocess.TimeoutExpired(args, github.TIMEOUT_S)

    monkeypatch.setattr(github.subprocess, "run", offline)
    for _ in range(3):
        with pytest.raises(github.GitHubError, match="did not finish"):
            mirror.push("abc1234", "main")

    with pytest.raises(github.GitHubError, match="skipped"):
        mirror.push("abc1234", "main")

    assert len(calls) == 3
    assert breaker_for("github@someone/config").state == "open"


def test_a_success_resets_the_count(mirror, monkeypatch):
    results = iter([1, 1, 0, 1, 1])

    def run(args, **kwargs):
        return subprocess.CompletedProcess(args, next(results), stdout="", stderr="rejected")

    monkeypatch.setattr(github.subprocess, "run", run)
    for _ in range(2):
        with pytest.raises(github.GitHubError, match="failed: rejected"):
            mirror.push("abc1234", "main")
    mirror.push("abc1234", "main")
    for _ in range(2):
        with pytest.raises(github.GitHubError, match="failed"):
            mirror.push("abc1234", "main")

    assert breaker_for("github@someone/config").state == "closed"
