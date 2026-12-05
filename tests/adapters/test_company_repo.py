"""The fix as a branch and pull request on the company's config repository: local bare repositories and a fake gh only.

No test reaches GitHub or any network. A GitHub-style remote (`owner/repo`) is cloned from a local bare
repository through `url`, and `gh` is a fake that records its calls.
"""

from __future__ import annotations

import os
import re
import subprocess

import pytest

from cha_bagan.adapters.git_remediation import company
from cha_bagan.adapters.git_remediation.company import FieldChange, RemoteError, propose, safe_branch
from cha_bagan.adapters.git_remediation.gitops import GitOpsTarget, Override
from cha_bagan.core.saga import read_field

FIELD = "trafficPolicy.connectionPool.tcp.maxConnections"
PATH = "mesh/destinationrules/ledger-service.yaml"
FILE = """\
apiVersion: networking.istio.io/v1beta1
kind: DestinationRule
metadata:
  name: ledger-service
  namespace: payments
spec:
  host: ledger-service
  trafficPolicy:
    connectionPool:
      tcp:
        maxConnections: 20  # capped during the load test
    outlierDetection:
      consecutive5xxErrors: 5
"""
FIX = [FieldChange(FIELD, "20", "200")]
SLUG = "company/mesh-config"
ENV = os.environ | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "dev",
                    "GIT_AUTHOR_EMAIL": "dev@example.test", "GIT_COMMITTER_NAME": "dev",
                    "GIT_COMMITTER_EMAIL": "dev@example.test"}


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True, env=ENV).stdout.strip()


def _target(remote: str = SLUG, **kwargs) -> GitOpsTarget:
    return GitOpsTarget(remote=remote, controller="Argo CD", default_namespace="payments",
                        overrides=(Override("DestinationRule", "payments", "ledger-service", PATH),), **kwargs)


class FakeGh:
    """Remembers pull requests by head branch. Never reaches GitHub."""

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str | None]] = []
        self.prs: dict[str, str] = {}

    def __call__(self, args, stdin):
        args = list(args)
        self.calls.append((args, stdin))
        head = args[args.index("--head") + 1]
        if args[1:3] == ["pr", "list"]:
            return self.prs.get(head, "") + "\n"
        if args[1:3] == ["pr", "create"]:
            self.prs[head] = f"https://github.com/{SLUG}/pull/{len(self.prs) + 1}"
            return f"Creating pull request\n{self.prs[head]}\n"
        raise AssertionError(args)

    def created(self) -> list[list[str]]:
        return [args for args, _ in self.calls if args[1:3] == ["pr", "create"]]


@pytest.fixture
def bare(tmp_path):
    """The company's repository: main holds the mapped file with the bad value, and one more commit."""
    seed, bare = tmp_path / "seed", tmp_path / "company.git"
    _git("init", "-q", "--bare", "-b", "main", str(bare))
    _git("init", "-q", "-b", "main", str(seed))
    (seed / "mesh" / "destinationrules").mkdir(parents=True)
    (seed / PATH).write_text(FILE)
    _git("-C", str(seed), "add", "-A")
    _git("-C", str(seed), "commit", "-q", "-m", "mesh config")
    (seed / "README").write_text("mesh config\n")
    _git("-C", str(seed), "add", "-A")
    _git("-C", str(seed), "commit", "-q", "-m", "readme")
    _git("-C", str(seed), "push", "-q", str(bare), "main")
    return bare


def _propose(tmp_path, bare, gh=None, *, changes=FIX, target=None, incident="INC-0042", action="ACT-1", git=None):
    return propose(target or _target(), folder=tmp_path / "data" / "gitops-remote" / "company", incident_id=incident,
                   action_id=action, kind="DestinationRule", name="ledger-service", changes=changes,
                   summary=[("Service", "ledger-service")], url=str(bare), git=git, gh=gh)


def _branches(bare) -> list[str]:
    return _git("--git-dir", str(bare), "branch", "--format=%(refname:short)").split()


def test_the_branch_starts_at_the_latest_base_and_changes_only_the_mapped_field(tmp_path, bare):
    gh = FakeGh()
    _propose(tmp_path, bare, gh, incident="INC-0001")  # a clone made earlier, before base moved on
    seed = bare.parent / "seed"
    (seed / "README").write_text("mesh config, newer\n")
    _git("-C", str(seed), "commit", "-q", "-am", "newer base")
    _git("-C", str(seed), "push", "-q", str(bare), "main")

    out = _propose(tmp_path, bare, gh)

    assert out.status == "opened" and out.branch == "sardar/inc-0042-act-1" and out.path == PATH
    assert _git("--git-dir", str(bare), "rev-parse", out.branch) == out.commit
    assert _git("--git-dir", str(bare), "rev-parse", f"{out.commit}^") == _git("--git-dir", str(bare), "rev-parse", "main")
    assert _git("--git-dir", str(bare), "diff", "--name-only", "main", out.branch).split() == [PATH]
    after = _git("--git-dir", str(bare), "show", f"{out.branch}:{PATH}")
    assert read_field(after, FIELD) == "200"
    assert after == FILE.replace("maxConnections: 20  #", "maxConnections: 200  #").rstrip("\n")  # comment and order kept
    message = _git("--git-dir", str(bare), "log", "-1", "--format=%B", out.branch)
    assert message.splitlines()[0] == f"INC-0042: DestinationRule/ledger-service {FIELD} 20 -> 200"
    assert f"Set {FIELD} in {PATH} from 20 to 200." in message
    assert read_field(_git("--git-dir", str(bare), "show", f"main:{PATH}"), FIELD) == "20"  # base is untouched


def test_the_pull_request_is_opened_through_gh_with_the_base_head_and_title(tmp_path, bare):
    gh = FakeGh()

    out = _propose(tmp_path, bare, gh)

    [create] = gh.created()
    assert create[create.index("--repo") + 1] == SLUG
    assert create[create.index("--base") + 1] == "main"
    assert create[create.index("--head") + 1] == "sardar/inc-0042-act-1"
    assert create[create.index("--title") + 1] == f"Sardar fix for INC-0042: DestinationRule/ledger-service {FIELD} 20 -> 200"
    body = next(stdin for args, stdin in gh.calls if args[1:3] == ["pr", "create"])
    assert f"Change: {FIELD} from 20 to 200" in body and "Service: ledger-service" in body
    assert out.pull_request == f"https://github.com/{SLUG}/pull/1" and not out.reused


def test_running_the_same_action_twice_gives_one_commit_and_one_pull_request(tmp_path, bare):
    gh = FakeGh()

    first = _propose(tmp_path, bare, gh)
    second = _propose(tmp_path, bare, gh)

    assert second.status == "opened" and second.reused
    assert (second.commit, second.pull_request, second.branch) == (first.commit, first.pull_request, first.branch)
    assert _git("--git-dir", str(bare), "rev-list", "--count", f"main..{first.branch}") == "1"
    assert len(gh.created()) == 1


def test_a_wrong_old_value_is_refused_and_nothing_is_committed(tmp_path, bare):
    gh = FakeGh()

    out = _propose(tmp_path, bare, gh, changes=[FieldChange(FIELD, "50", "200")])

    assert out.status == "refused" and "is 20" in out.reason and "not 50" in out.reason and not out.commit
    assert _branches(bare) == ["main"] and gh.calls == []


@pytest.mark.parametrize("override, changes, said", [
    ("mesh/destinationrules/missing.yaml", FIX, "is not in the repository"),
    (PATH, [FieldChange("trafficPolicy.loadBalancer.simple", "ROUND_ROBIN", "LEAST_REQUEST")], "is not in"),
])
def test_a_missing_file_or_field_is_refused(tmp_path, bare, override, changes, said):
    target = GitOpsTarget(remote=SLUG, default_namespace="payments",
                          overrides=(Override("DestinationRule", "payments", "ledger-service", override),))
    gh = FakeGh()

    out = _propose(tmp_path, bare, gh, changes=changes, target=target)

    assert out.status == "refused" and said in out.reason and not out.commit
    assert _branches(bare) == ["main"] and gh.calls == []


def test_a_refused_push_is_a_reason_without_the_token_and_opens_no_pull_request(tmp_path, bare):
    gh = FakeGh()

    def git(args, stdin):
        if "push" in args:
            raise RemoteError("git push failed: remote: Permission denied. fatal: unable to access "
                              "'https://x-access-token:ghs_abcdefghijklmnop1234@github.com/company/mesh-config.git/'")
        return company.run_command(args, stdin)

    out = _propose(tmp_path, bare, gh, git=git)

    assert out.status == "not_published" and "Permission denied" in out.reason
    assert "ghs_" not in out.reason and "x-access-token" not in out.reason
    assert _branches(bare) == ["main"] and gh.calls == []


def test_a_clone_failure_or_a_missing_gh_is_a_reason(tmp_path, bare, monkeypatch):
    out = _propose(tmp_path, tmp_path / "no-such-repo.git", FakeGh())
    assert out.status == "not_published" and "git clone failed" in out.reason

    monkeypatch.setattr(company.shutil, "which", lambda name: None)
    out = propose(_target(), folder=tmp_path / "wc", incident_id="INC-1", action_id="A", kind="DestinationRule",
                  name="ledger-service", changes=FIX)
    assert out.status == "not_published" and out.reason == "the gh command is not installed"


def test_a_local_path_remote_gets_the_branch_pushed_and_no_pull_request(tmp_path, bare):
    out = propose(_target(remote=str(bare)), folder=tmp_path / "wc", incident_id="INC-0042", action_id="ACT-1",
                  kind="DestinationRule", name="ledger-service", changes=FIX)

    assert out.status == "pushed" and not out.pull_request
    assert out.branch in _branches(bare)
    assert read_field(_git("--git-dir", str(bare), "show", f"{out.branch}:{PATH}"), FIELD) == "200"


def test_an_incident_id_with_odd_characters_gives_a_safe_branch_name(tmp_path, bare):
    branch = safe_branch("INC 7/../Ünï;rm -rf ~^:x?*[", "ACT..lock/@{1}")

    assert re.fullmatch(r"sardar/[a-z0-9._-]+", branch) and ".." not in branch and not branch.endswith(".lock")
    _git("check-ref-format", "--branch", branch)
    out = _propose(tmp_path, bare, FakeGh(), incident="INC 7/../Ünï;rm -rf ~^:x?*[", action="ACT..lock/@{1}")
    assert out.status == "opened" and out.branch == branch and branch in _branches(bare)


@pytest.mark.parametrize("remote, github", [
    ("company/mesh-config", True), ("./mesh-config", False), ("/srv/git/mesh.git", False),
    ("file:///srv/git/mesh.git", False),
])
def test_the_remote_says_whether_it_is_on_github(remote, github):
    assert company.is_github(remote) is github
    assert company.remote_url(remote).startswith("https://github.com/") is github


def test_an_unsupported_remote_is_a_reason():
    with pytest.raises(RemoteError):
        company.remote_url("git@github.com:company/mesh-config.git")
