"""An approved Git fix proposed to the company's config repository, end to end through the API and the worker.

The company repository is a local bare repository built from the incident's own cause, and gh is a fake.
Nothing reaches GitHub or any network.
"""

from __future__ import annotations

import os
import subprocess

import pytest
import yaml
from fastapi.testclient import TestClient

from cha_bagan.adapters.git_remediation import company
from cha_bagan.adapters.git_remediation.company import RemoteError
from cha_bagan.adapters.git_remediation.gitops import GitOpsTarget
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.app import company_pr, git_fix
from cha_bagan.core.saga import read_field
from cha_bagan.worker.jobs import process_next_action, process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}
TARGET = GitOpsTarget(remote="company/mesh-config", controller="Argo CD", default_namespace="payments")
ENV = os.environ | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "dev",
                    "GIT_AUTHOR_EMAIL": "dev@example.test", "GIT_COMMITTER_NAME": "dev",
                    "GIT_COMMITTER_EMAIL": "dev@example.test"}


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True, env=ENV).stdout.strip()


class FakeGh:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.prs: dict[str, str] = {}

    def __call__(self, args, stdin):
        args = list(args)
        self.calls.append(args)
        head = args[args.index("--head") + 1]
        if args[1:3] == ["pr", "create"]:
            self.prs[head] = "https://github.com/company/mesh-config/pull/7"
            return self.prs[head] + "\n"
        return self.prs.get(head, "")


@pytest.fixture
def client(tmp_path):
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))
    assert client.put("/api/settings", json={"reasoning_adapter": "rules"}, headers=ENGINEER).status_code == 200
    client.db = tmp_path / "platform.db"
    return client


def _fixed(client, monkeypatch, target: GitOpsTarget | None) -> dict:
    """Scenario G's revert, approved and run as a Git fix. Returns the incident after the fix."""
    if target is not None:
        monkeypatch.setattr(git_fix, "load_gitops", lambda path=None: target)
        monkeypatch.setattr(company_pr, "load_gitops", lambda path=None: target)
    assert client.put("/api/settings", json={"remediation_adapter": "git"}, headers=ENGINEER).status_code == 200
    run = client.post("/api/runs", json={"scenario": "G"}, headers=SRE).json()["run_id"]
    process_next_job(Store(client.db))
    [incident_id] = client.get(f"/api/runs/{run}").json()["incident_ids"]
    incident = client.get(f"/api/incidents/{incident_id}").json()
    action = next(a for a in incident["plan"]["actions"] if a["action"] == "open_revert_pr")
    approval = {"plan_id": incident["plan"]["id"], "action_id": action["id"], "decision": "approve",
                "action_hash": action["action_hash"], "rationale": "checked with the author"}
    assert client.post(f"/api/incidents/{incident_id}/approvals", json=approval, headers=SRE).status_code == 200
    body = {"plan_id": incident["plan"]["id"], "action_id": action["id"], "idempotency_key": action["idempotency_key"]}
    assert client.post(f"/api/incidents/{incident_id}/actions", json=body, headers=SRE).status_code in (200, 202)
    assert process_next_action(Store(client.db), publish=target is None) is True
    incident = client.get(f"/api/incidents/{incident_id}").json()
    incident["item"] = {"incident_id": incident_id, "plan_id": incident["plan"]["id"], "action_id": action["id"]}
    return incident


def _company_repo(tmp_path, incident, *, value=None):
    """A bare repository whose mapped file holds the cause's fields at their current (bad) values."""
    cause = incident["attribution"]["cause"]
    fields = [(f["field"], f["current_value"]) for f in cause.get("fields") or [] if f.get("field")] or [
        (cause["field"], cause["current_value"])]
    spec: dict = {}
    for field, current in fields:
        node = spec
        *parents, leaf = field.split(".")
        for part in parents:
            node = node.setdefault(part, {})
        node[leaf] = value if value is not None else current
    path = TARGET.path_for(cause["object_kind"], cause["object_name"])
    seed, bare = tmp_path / "seed", tmp_path / "company.git"
    _git("init", "-q", "--bare", "-b", "main", str(bare))
    _git("init", "-q", "-b", "main", str(seed))
    (seed / path).parent.mkdir(parents=True)
    (seed / path).write_text(yaml.safe_dump({"kind": cause["object_kind"], "metadata": {"name": cause["object_name"]},
                                             "spec": spec}, sort_keys=False))
    _git("-C", str(seed), "add", "-A")
    _git("-C", str(seed), "commit", "-q", "-m", "mesh config")
    _git("-C", str(seed), "push", "-q", str(bare), "main")
    return bare, path, fields


def _events(client, incident) -> list[dict]:
    return client.get(f"/api/history/{incident['id']}").json()


def test_an_approved_git_fix_opens_one_pull_request_on_the_company_repository(client, tmp_path, monkeypatch):
    incident = _fixed(client, monkeypatch, TARGET)
    bare, path, fields = _company_repo(tmp_path, incident)
    gh, store = FakeGh(), Store(client.db)

    record = company_pr.propose_fix(store, incident["item"], url=str(bare), gh=gh)

    assert record["status"] == "opened" and record["pull_request"] == "https://github.com/company/mesh-config/pull/7"
    assert record["branch"] == company.safe_branch(incident["id"], incident["item"]["action_id"])
    assert _git("--git-dir", str(bare), "rev-parse", record["branch"]) == record["commit"]
    assert _git("--git-dir", str(bare), "diff", "--name-only", "main", record["branch"]).split() == [path]
    after = _git("--git-dir", str(bare), "show", f"{record['branch']}:{path}")
    cause = incident["attribution"]["cause"]
    assert read_field(after, cause["field"]) == str(cause["previous_value"])
    [note] = [e for e in _events(client, incident) if e["data"].get("company_pr")]
    assert note["note"].startswith("Pull request opened on company/mesh-config; waiting for a person to merge it "
                                   "and for Argo CD to sync it.")
    assert record["pull_request"] in note["note"] and record["commit"][:7] in note["note"]

    assert company_pr.propose_fix(store, incident["item"], url=str(bare), gh=gh) is None  # the same action again
    assert [e for e in _events(client, incident) if e["data"].get("company_pr")] == [note]
    assert sum(1 for call in gh.calls if call[1:3] == ["pr", "create"]) == 1


def test_a_value_changed_since_is_refused_with_no_commit_and_the_local_fix_stands(client, tmp_path, monkeypatch):
    incident = _fixed(client, monkeypatch, TARGET)
    bare, _, _ = _company_repo(tmp_path, incident, value="12345")

    record = company_pr.propose_fix(Store(client.db), incident["item"], url=str(bare), gh=FakeGh())

    assert record["status"] == "refused" and not record["commit"]
    assert _git("--git-dir", str(bare), "branch", "--format=%(refname:short)").split() == ["main"]
    [event] = [e for e in _events(client, incident) if e["data"].get("company_pr")]
    assert event["note"].startswith("Not proposed to company/mesh-config:") and "No commit was made" in event["note"]
    assert client.get(f"/api/incidents/{incident['id']}").json()["status"] == incident["status"]


def test_a_push_failure_is_a_recorded_note_and_the_local_fix_stands(client, tmp_path, monkeypatch):
    incident = _fixed(client, monkeypatch, TARGET)
    bare, _, _ = _company_repo(tmp_path, incident)

    def git(args, stdin):
        if "push" in args:
            raise RemoteError("git push failed: remote: Permission to company/mesh-config.git denied")
        return company.run_command(args, stdin)

    record = company_pr.propose_fix(Store(client.db), incident["item"], url=str(bare), git=git, gh=FakeGh())

    assert record["status"] == "not_published" and "denied" in record["reason"]
    [event] = [e for e in _events(client, incident) if e["data"].get("company_pr")]
    assert event["note"].startswith("Not published to company/mesh-config: git push failed")
    assert event["note"].endswith("The local fix stands")
    assert client.get(f"/api/incidents/{incident['id']}").json()["status"] == incident["status"]


def test_an_empty_remote_leaves_the_fix_as_it_was(client, tmp_path, monkeypatch):
    incident = _fixed(client, monkeypatch, None)  # the shipped config/gitops.yaml, remote "", with publishing on

    assert company_pr.propose_fix(Store(client.db), incident["item"]) is None
    assert not (tmp_path / "gitops-remote").exists()
    events = _events(client, incident)
    assert not any("company_pr" in e["data"] for e in events)
    assert any(e["event_type"] == "action_executed" and e["data"].get("git_change", {}).get("kind") == "pull_request"
               for e in events)
