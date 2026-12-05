"""The GitOps file mapping, and a fix's commit and branch in a local bare repository standing in for the company repo."""

from __future__ import annotations

import subprocess
from datetime import datetime
from types import SimpleNamespace

import pytest

from cha_bagan.adapters.git_remediation import Change, LocalGitRepo, gitops
from cha_bagan.adapters.git_remediation.gitops import GitOpsTarget, Override
from cha_bagan.core.config import ConfigError
from cha_bagan.core.saga import read_field

TIMEOUT = "trafficPolicy.connectionPool.tcp.maxConnections"
OLD_PATH = "destinationrules/ledger-service.yaml"
AT = datetime.fromisoformat("2026-12-03T01:25:00+06:00")


def _git(*args, cwd=None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def test_the_setting_is_off_when_the_remote_is_empty(tmp_path):
    loaded = gitops.from_dict({"remote": ""})

    assert not loaded.enabled
    assert gitops.moves(loaded, [SimpleNamespace(path=OLD_PATH, object_kind="DestinationRule", object_name="x")]) == {}


def test_the_shipped_placeholder_file_is_off():
    loaded = gitops.load()

    assert not loaded.enabled and loaded.controller == "Argo CD"


def test_the_pattern_maps_an_object_to_its_file():
    target = gitops.from_dict({"remote": "company/config", "default_namespace": "payments"})

    assert target.path_for("DestinationRule", "ledger-service") == "payments/destinationrule/ledger-service.yaml"
    assert target.path_for("VirtualService", "ledger", namespace="edge") == "edge/virtualservice/ledger.yaml"


def test_an_override_wins_over_the_pattern_for_its_object():
    target = gitops.from_dict({
        "remote": "company/config", "default_namespace": "payments",
        "overrides": [{"kind": "DestinationRule", "name": "ledger-service", "path": "mesh/ledger.yaml"}],
    })

    assert target.path_for("DestinationRule", "ledger-service") == "mesh/ledger.yaml"
    assert target.path_for("DestinationRule", "other") == "payments/destinationrule/other.yaml"


def test_the_moves_rename_each_recorded_file_to_its_place_in_the_company_repo():
    target = gitops.from_dict({"remote": "company/config", "default_namespace": "payments"})
    revisions = [SimpleNamespace(path=OLD_PATH, object_kind="DestinationRule", object_name="ledger-service")]

    assert gitops.moves(target, revisions) == {OLD_PATH: "payments/destinationrule/ledger-service.yaml"}


@pytest.mark.parametrize("data", [
    {"remote": "company/config", "pattern": "{namespace}/{owner}.yaml"},
    {"remote": "company/config", "pattern": "../{name}.yaml"},
    {"remote": "company/config", "overrides": [{"kind": "DestinationRule", "name": "x", "path": "../escape.yaml"}]},
    {"remote": "bad remote; rm -rf"},
    {"remote": "company/config", "overrides": [{"kind": "DestinationRule"}]},
])
def test_a_bad_mapping_is_refused_with_a_clear_message(data):
    with pytest.raises(ConfigError):
        gitops.from_dict(data)


def test_a_bad_name_is_refused_when_mapping_an_object():
    target = gitops.from_dict({"remote": "company/config"})

    with pytest.raises(ConfigError):
        target.path_for("DestinationRule", "../etc")


def test_a_fix_is_committed_on_a_branch_of_a_bare_company_repository(tmp_path):
    """The mapped path, one commit and one branch, pushed to a bare repository that stands in for the company's."""
    target = GitOpsTarget(remote="company/config", default_namespace="payments",
                          overrides=(Override("DestinationRule", "payments", "ledger-service", "mesh/ledger.yaml"),))
    path = target.path_for("DestinationRule", "ledger-service")
    history = [Change("a41f9c2", path, TIMEOUT, "200", "20", "farhana@example.test", AT, "cap it")]
    repo = LocalGitRepo(tmp_path / "repo", sync=lambda revision: "", approved_by="sumaiya")
    repo.seed(history)
    text = repo.read(path)
    assert read_field(text, TIMEOUT) == "20"
    branch = "cha-bagan/test-fix"
    repo.open_pr(branch, path, text.replace("maxConnections: 20", "maxConnections: 200"), "set maxConnections = 200")
    bare = tmp_path / "company.git"
    _git("init", "-q", "--bare", "-b", "main", str(bare))
    _git("-C", str(repo.root), "push", "-q", str(bare), f"{branch}:refs/heads/{branch}", "main:refs/heads/main")

    assert branch in _git("--git-dir", str(bare), "branch", "--format=%(refname:short)").split()
    assert read_field(_git("--git-dir", str(bare), "show", f"{branch}:{path}"), TIMEOUT) == "200"
    assert read_field(_git("--git-dir", str(bare), "show", f"main:{path}"), TIMEOUT) == "20"  # main is unchanged


def test_the_remote_can_come_from_the_environment(monkeypatch):
    from cha_bagan.adapters.git_remediation import gitops

    monkeypatch.delenv(gitops.REMOTE_ENV, raising=False)
    assert gitops.load().remote == ""  # the shipped file: off
    monkeypatch.setenv(gitops.REMOTE_ENV, "acme/mesh-config")
    assert gitops.load().remote == "acme/mesh-config"
    monkeypatch.setenv(gitops.REMOTE_ENV, "bad remote;rm")
    with pytest.raises(ConfigError):
        gitops.load()
