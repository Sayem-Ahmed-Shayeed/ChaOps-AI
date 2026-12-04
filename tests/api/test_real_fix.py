"""Every fix that runs is a real change in Git, and can be published to GitHub as a commit or a pull request."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from cha_bagan.adapters.git_remediation import github
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.app.git_fix import kubectl_patch, repository_folder
from cha_bagan.worker.jobs import process_next_action, process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "platform.db"


@pytest.fixture
def client(db):
    client = TestClient(create_app(db_path=db))
    client.put("/api/settings", json={"reasoning_adapter": "rules"}, headers=ENGINEER)
    return client


@pytest.fixture
def fake_github(monkeypatch):
    """GitHub set to someone/config, with every push and pull request recorded instead of sent.

    Set `fail` to a message and every push raises GitHubError with it.
    """
    fake = SimpleNamespace(pushed=[], opened=[], fail=None)

    def push(mirror, local, name):
        if fake.fail:
            raise github.GitHubError(fake.fail)
        fake.pushed.append((local, mirror.branch(name)))

    def open_pr(mirror, base, head, title, body):
        fake.opened.append((base, head, title, body))
        return "https://x/pull/7"

    monkeypatch.setenv(github.REPO_ENV, "someone/config")
    monkeypatch.setattr(github.shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(github.GitHubMirror, "push", push)
    monkeypatch.setattr(github.GitHubMirror, "open_pr", open_pr)
    return fake


def _load(client, db, scenario: str) -> dict:
    run = client.post("/api/runs", json={"scenario": scenario, "reading": "corrected"}, headers=SRE).json()["run_id"]
    process_next_job(Store(db))
    [incident_id] = client.get(f"/api/runs/{run}").json()["incident_ids"]
    return client.get(f"/api/incidents/{incident_id}").json()


def _offered(incident) -> dict:
    return next(a for a in incident["plan"]["actions"] if a["decision"] != "refused")


def _run_fix(client, db, incident, *, publish: bool = True) -> list[dict]:
    plan, action = incident["plan"]["id"], _offered(incident)
    approve = {"plan_id": plan, "action_id": action["id"], "decision": "approve",
               "action_hash": action["action_hash"], "rationale": "restore the pool"}
    assert client.post(f"/api/incidents/{incident['id']}/approvals", json=approve, headers=SRE).status_code == 200
    run = {"plan_id": plan, "action_id": action["id"], "idempotency_key": action["idempotency_key"]}
    assert client.post(f"/api/incidents/{incident['id']}/actions", json=run, headers=SRE).status_code == 202
    assert process_next_action(Store(db), publish=publish) is True  # publish=True: as the worker's own loop does
    return client.get(f"/api/history/{incident['id']}").json()


def _adds(diff: str, line: str) -> bool:
    return any(x.startswith("+") and x.strip("+ ") == line for x in diff.splitlines())


def _removes(diff: str, line: str) -> bool:
    return any(x.startswith("-") and x.strip("- ") == line for x in diff.splitlines())


def _git(folder, *args) -> str:
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True).stdout


def test_a_direct_fix_is_a_real_commit_with_its_diff_and_the_kubectl_command(client, db):
    a = _load(client, db, "A")

    history = _run_fix(client, db, a)

    [executed] = [e for e in history if e["event_type"] == "action_executed"]
    change = executed["data"]["git_change"]
    assert change["kind"] == "direct" and "error" not in change
    assert change["path"] == "destinationrules/ledger-service.yaml"
    for removed, added in (("maxConnections: 20", "maxConnections: 200"),
                           ("http1MaxPendingRequests: 10", "http1MaxPendingRequests: 1024")):
        assert _removes(change["diff"], removed) and _adds(change["diff"], added)
    assert change["kubectl"] == (
        "kubectl patch destinationrule ledger-service --type=json -p '["
        '{"op":"add","path":"/spec/trafficPolicy/connectionPool/tcp/maxConnections","value":200},'
        '{"op":"add","path":"/spec/trafficPolicy/connectionPool/http/http1MaxPendingRequests","value":1024}]\''
    )
    assert f"committed to Git as {change['commit'][:7]}" in executed["note"]

    folder = repository_folder(Store(db), a["id"])
    assert _git(folder, "rev-parse", "main").strip() == change["commit"]
    message = _git(folder, "log", "-1", "--format=%B", "main")
    assert message.startswith(
        f"{a['id']}: roll_back DestinationRule/ledger-service: maxConnections = 200, http1MaxPendingRequests = 1024"
    )
    assert "approval by sumaiya" in message
    assert "maxConnections: 200" in _git(folder, "show", f"main:{change['path']}")
    # published nowhere: no GitHub repository is set
    assert not any(e["data"].get("github") for e in history)


def test_a_revert_run_on_the_simulated_cluster_is_also_a_real_commit(client, db):
    """Claude often proposes the rollback as open_revert_pr. Without the Git remediation it still changes the
    cluster, so it is still committed: any executed step that sets config fields is."""
    g = _load(client, db, "G")
    assert _offered(g)["action"] == "open_revert_pr"

    history = _run_fix(client, db, g, publish=False)

    executed = next(e for e in history if e["event_type"] == "action_executed")
    change = executed["data"]["git_change"]
    assert change["kind"] == "direct" and "error" not in change and change["commit"]
    assert _adds(change["diff"], "maxConnections: 200")


def test_with_a_github_repository_set_the_change_is_published_once(client, db, fake_github):
    a = _load(client, db, "A")

    history = _run_fix(client, db, a)

    [published] = [e for e in history if e["data"].get("github")]
    commit = next(e for e in history if e["event_type"] == "action_executed")["data"]["git_change"]["commit"]
    prefix = repository_folder(Store(db), a["id"]).name
    assert fake_github.pushed == [(commit, f"{prefix}/main")]
    assert fake_github.opened == []  # a direct fix is a commit, not a pull request
    assert published["note"] == f"Published to GitHub: https://github.com/someone/config/commit/{commit}"


def test_a_github_failure_is_recorded_and_the_fix_still_stands(client, db, fake_github):
    fake_github.fail = "git push failed: could not resolve host"
    a = _load(client, db, "A")

    history = _run_fix(client, db, a)

    assert any(e["note"].startswith("Not published to GitHub: git push failed") for e in history)
    assert client.get(f"/api/incidents/{a['id']}").json()["status"] in ("VERIFYING", "RESOLVED")


def test_the_kubectl_command_refuses_anything_it_would_have_to_quote():
    assert kubectl_patch("DestinationRule/x", [("http[0].retries.attempts", "3")]) == (
        "kubectl patch destinationrule x --type=json -p '[{\"op\":\"add\",\"path\":\"/spec/http/0/retries/attempts\","
        "\"value\":3}]'"
    )
    assert kubectl_patch("DestinationRule/x", [("a.b", "x'; rm -rf /")]) is None
    assert kubectl_patch("DestinationRule/x", [("subsets[canary].weight", "5")]) is None


def test_a_git_fix_opens_the_real_pull_request_then_pushes_the_merge(client, db, fake_github):
    assert client.put("/api/settings", json={"remediation_adapter": "git"}, headers=ENGINEER).status_code == 200
    g = _load(client, db, "G")
    assert _offered(g)["action"] == "open_revert_pr"

    history = _run_fix(client, db, g)

    change = next(e for e in history if e["event_type"] == "action_executed")["data"]["git_change"]
    assert change["kind"] == "pull_request" and change["branch"].startswith("cha-bagan/")
    assert _adds(change["diff"], "maxConnections: 200")
    prefix = repository_folder(Store(db), g["id"]).name
    merge = change["commit"]
    assert fake_github.pushed == [
        (f"{merge}^1", f"{prefix}/main"),  # the config before the fix
        (f"refs/heads/{change['branch']}", f"{prefix}/{change['branch']}"),
        (merge, f"{prefix}/main"),  # marks the pull request merged
    ]
    [(base, head, title, body)] = fake_github.opened
    assert (base, head) == ("main", change["branch"]) and title.startswith(f"{g['id']}: ")
    assert "kubectl patch" in body and "Approved in Sardar by:" in body
    assert any(e["note"] == "Published to GitHub: https://x/pull/7" for e in history)


def test_only_the_worker_loop_publishes(client, db, fake_github):
    """The scorecard, Judge mode and tests run actions through process_next_action too: they never publish."""
    a = _load(client, db, "A")

    history = _run_fix(client, db, a, publish=False)

    assert fake_github.pushed == [] and not any(e["data"].get("github") for e in history)
