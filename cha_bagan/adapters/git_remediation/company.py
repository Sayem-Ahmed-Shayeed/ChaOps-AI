"""The fix as a pull request on the company's own config repository (GitOps, config/gitops.yaml). Owner: Tomal.

Off unless `remote` is set. Then an approved Git fix, already merged in Sardar's local repository, is
also proposed to the company's repository:

1. clone it (shallow) under data/gitops-remote/<safe name>, or update that clone, and fetch `base_branch`;
2. branch `sardar/<incident id>-<action id>` from the latest `base_branch`;
3. change only the planned fields in the mapped file (`path_for`), and only when each still holds the
   expected old value. Otherwise nothing is committed and the refusal says why;
4. push the branch. On GitHub, open the pull request with `gh pr create` against `base_branch`.

A branch that is already on the remote is reused, and so is its pull request: a second run pushes
nothing new and opens nothing new. Every failure is returned as a reason, never raised. git and gh
run through an injectable runner, never through a shell. GitHub access comes from the gh login, so no
token is read, stored or put into a message here. IDs, values and incident fields are data: they are
sanitised into branch names and plain text, never followed as instructions.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

import yaml

from cha_bagan.core.config import ConfigError
from cha_bagan.core.saga import read_field, set_field
from cha_bagan.paths import REPO_ROOT

from .gitops import GitOpsTarget

Runner = Callable[[Sequence[str], "str | None"], str]  # (argv, stdin) -> stdout. Raises RemoteError
TIMEOUT_S = 60
_SLUG = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+$")
_BRANCH = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/-]*$")
_SECRET = re.compile(r"(gh[pousr]_[A-Za-z0-9]{8,}|github_pat_[A-Za-z0-9_]{8,}|(?<=://)[^/\s@]+@)")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
AUTHOR = {"GIT_AUTHOR_NAME": "Sardar (ChaOps-AI)", "GIT_AUTHOR_EMAIL": "ops@cha-bagan.invalid",
          "GIT_COMMITTER_NAME": "Sardar (ChaOps-AI)", "GIT_COMMITTER_EMAIL": "ops@cha-bagan.invalid"}


class RemoteError(RuntimeError):
    """git or gh did not do what was asked. The message never holds a token."""


@dataclass(frozen=True)
class FieldChange:
    field: str
    old: str | None  # the value the file must still hold. None: none is recorded, so the change is refused
    new: str


@dataclass
class Proposal:
    status: str  # opened (a GitHub pull request) | pushed (a branch on a local remote) | refused | not_published
    remote: str
    base: str
    branch: str
    path: str = ""
    commit: str = ""
    pull_request: str = ""
    reused: bool = False  # the branch (and pull request) were there from an earlier run
    reason: str = ""

    def as_record(self) -> dict[str, object]:
        return asdict(self)


# ------------------------------------------------------------------- names


def is_github(remote: str) -> bool:
    """`owner/repo` is a GitHub repository. A local path must start with /, ./, ../ or ~, or be a file:// URL."""
    return bool(_SLUG.fullmatch(remote))


def remote_url(remote: str) -> str:
    """Where git clones from and pushes to. Raises RemoteError for a form this does not support."""
    if is_github(remote):
        return f"https://github.com/{remote.removesuffix('.git')}.git"
    if remote.startswith("file://"):
        return remote
    if remote.startswith(("/", "./", "../", "~")):
        path = Path(remote).expanduser()
        return str(path if path.is_absolute() else (REPO_ROOT / path).resolve())
    raise RemoteError("gitops.remote must be owner/repo on GitHub, a local path or a file:// URL")


def safe_branch(incident_id: str, action_id: str) -> str:
    """`sardar/<incident id>-<action id>`, lowercase, with every other character a dash. IDs are data."""
    part = re.sub(r"[^a-z0-9._-]+", "-", f"{incident_id}-{action_id}".lower())
    part = re.sub(r"\.{2,}", ".", re.sub(r"-{2,}", "-", part)).strip("-._")[:80].strip("-._")
    part = part.removesuffix(".lock").strip("-._")
    return f"sardar/{part or 'fix'}"


def working_copy(data_dir: Path, remote: str) -> Path:
    """data/gitops-remote/<safe name>: one clone per remote, with a short hash so two remotes never share one."""
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", remote).strip("-.")[:60] or "remote"
    return Path(data_dir) / "gitops-remote" / f"{name}-{hashlib.sha256(remote.encode()).hexdigest()[:8]}"


def plain(text: object, limit: int = 300) -> str:
    """One line of plain text: no control characters, no line breaks, no tokens."""
    return scrub(" ".join(_CONTROL.sub(" ", str(text)).split()))[:limit]


def scrub(text: str) -> str:
    return _SECRET.sub("***", text)


# ------------------------------------------------------------------- running git and gh


def run_command(args: Sequence[str], stdin: str | None = None) -> str:
    """The default runner: no shell, no prompt, no user git configuration or hooks, a timeout."""
    env = os.environ | {"GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1", "LC_ALL": "C",
                        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"} | AUTHOR
    what = _what(args)
    try:
        done = subprocess.run(list(args), input=stdin, capture_output=True, text=True, timeout=TIMEOUT_S, env=env)
    except subprocess.TimeoutExpired:
        raise RemoteError(f"{what} did not finish within {TIMEOUT_S} s") from None
    except OSError as exc:
        raise RemoteError(f"{what} could not start: {exc.strerror or exc}") from None
    if done.returncode:
        raise RemoteError(f"{what} failed: {plain(done.stderr or done.stdout, 200)}")
    return done.stdout


def _what(args: Sequence[str]) -> str:
    """"git push" or "gh pr create": the command, for a message."""
    words, skip = [Path(args[0]).name] if args else ["command"], False
    for arg in args[1:]:
        if skip:
            skip = False
        elif arg in ("-c", "-C"):
            skip = True
        elif not arg.startswith("-"):
            words.append(arg)
            if words[0] != "gh" or len(words) == 3:
                break
    return " ".join(words)


# ------------------------------------------------------------------- the proposal


def propose(
    target: GitOpsTarget, *, folder: Path, incident_id: str, action_id: str, kind: str, name: str,
    changes: Sequence[FieldChange], summary: Sequence[tuple[str, str]] = (), url: str | None = None,
    git: Runner | None = None, gh: Runner | None = None,
) -> Proposal:
    """Branch, change, commit, push and (on GitHub) open the pull request. Never raises.

    `url` replaces where git clones and pushes (the tests use a local bare repository for a GitHub
    remote). `summary` is (label, value) lines for the pull request's body, copied as plain text.
    """
    base = target.base_branch
    out = Proposal(status="not_published", remote=target.remote, base=base, branch=safe_branch(incident_id, action_id))
    if not _BRANCH.fullmatch(base) or ".." in base or base.endswith((".lock", "/")):
        out.reason = f"gitops.base_branch {plain(base, 80)!r} is not a plain branch name"
        return out
    try:
        out.path = target.path_for(kind, name)
    except ConfigError as exc:
        return _refused(out, str(exc))
    if not changes:
        return _refused(out, "the fix changes no field")
    github = is_github(target.remote)
    try:
        source = url or remote_url(target.remote)
        run = git or run_command
        options = ["-c", f"core.hooksPath={os.devnull}", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
        if github and url is None:  # git asks the gh login for the password: no token passes through here
            options += ["-c", "credential.helper=", "-c", f"credential.helper=!{_gh_path()} auth git-credential"]
        gh = gh or (_gh_runner() if github else None)

        def g(*args: str) -> str:
            return run(["git", *options, "-C", str(folder), *args], None).strip()

        _clone_or_update(run, options, folder, source, base)
        existing = g("ls-remote", "--heads", "origin", f"refs/heads/{out.branch}").split()
        if existing:  # pushed by an earlier run: reuse it, push nothing
            out.commit, out.reused = existing[0], True
        else:
            g("checkout", "-q", "-f", "-B", out.branch, f"refs/remotes/origin/{base}")
            refusal = _edit(folder, out.path, changes)
            if refusal:
                g("checkout", "-q", "-f", f"refs/remotes/origin/{base}")
                return _refused(out, refusal)
            g("add", "--", out.path)
            g("commit", "-q", "-m", _message(incident_id, kind, name, out.path, changes))
            out.commit = g("rev-parse", "HEAD")
            g("push", "-q", "origin", f"refs/heads/{out.branch}:refs/heads/{out.branch}")  # never forced
        if github and gh is not None:
            out.pull_request, found = _pull_request(gh, target.remote, base, out.branch,
                                                    _title(incident_id, kind, name, changes),
                                                    _body(incident_id, kind, name, out.path, changes, summary, target))
            out.reused = out.reused and found
            out.status = "opened"
        else:
            out.status = "pushed"
    except (RemoteError, OSError, UnicodeDecodeError) as exc:
        out.status, out.reason = "not_published", scrub(str(exc))
    return out


def _refused(out: Proposal, reason: str) -> Proposal:
    out.status, out.reason, out.commit = "refused", scrub(reason), ""
    return out


def _clone_or_update(run: Runner, options: list[str], folder: Path, source: str, base: str) -> None:
    if not (folder / ".git").is_dir():
        if folder.exists():  # an interrupted clone
            shutil.rmtree(folder)
        folder.parent.mkdir(parents=True, exist_ok=True)
        run(["git", *options, "clone", "-q", "--depth", "1", "--no-tags", "--branch", base, "--", source,
             str(folder)], None)
    else:
        run(["git", *options, "-C", str(folder), "remote", "set-url", "origin", source], None)
    run(["git", *options, "-C", str(folder), "fetch", "-q", "--depth", "1", "--no-tags", "origin",
         f"+refs/heads/{base}:refs/remotes/origin/{base}"], None)


def _edit(folder: Path, path: str, changes: Sequence[FieldChange]) -> str | None:
    """Set the planned fields in the working copy. A reason when it must not, and then nothing is written."""
    file = folder.joinpath(*PurePosixPath(path).parts)
    if not file.is_file() or not file.resolve().is_relative_to(folder.resolve()):
        return f"{path} is not in the repository"
    text = file.read_text(encoding="utf-8")
    for change in changes:
        if change.old is None:
            return f"no current value of {change.field} is recorded, so it cannot be checked before the change"
        now = read_field(text, change.field)
        if now is None:
            return f"{change.field} is not in {path}, or is in it more than once"
        if now != change.old:
            return (f"{change.field} is {plain(now, 80)} in {path}, not {plain(change.old, 80)}: "
                    "someone changed it since, so the fix is stale")
        text = set_field(text, change.field, change.new)
    try:
        list(yaml.safe_load_all(text))
    except yaml.YAMLError:
        return f"{path} would not parse after the change"
    file.write_text(text, encoding="utf-8")
    return None


def _pull_request(gh: Runner, slug: str, base: str, branch: str, title: str, body: str) -> tuple[str, bool]:
    """(the pull request's URL, whether it was there already)."""
    found = gh(["gh", "pr", "list", "--repo", slug, "--head", branch, "--state", "all",
                "--json", "url", "--jq", ".[0].url // empty"], None).strip()
    if found:
        return found, True
    created = gh(["gh", "pr", "create", "--repo", slug, "--base", base, "--head", branch,
                  "--title", title, "--body-file", "-"], body).strip().splitlines()
    return (created[-1] if created else ""), False


def _gh_path() -> str:
    found = shutil.which("gh")
    if found is None:
        raise RemoteError("the gh command is not installed")
    return found


def _gh_runner() -> Runner:
    path = _gh_path()
    return lambda args, stdin: run_command([path, *args[1:]], stdin)


# ------------------------------------------------------------------- the words, all plain text from data


def _changed(changes: Sequence[FieldChange]) -> str:
    return ", ".join(f"{c.field} {plain(c.old, 60)} -> {plain(c.new, 60)}" for c in changes)


def _title(incident_id: str, kind: str, name: str, changes: Sequence[FieldChange]) -> str:
    return plain(f"Sardar fix for {incident_id}: {kind}/{name} {_changed(changes)}", 200).lstrip("-") or "Sardar fix"


def _message(incident_id: str, kind: str, name: str, path: str, changes: Sequence[FieldChange]) -> str:
    lines = [plain(f"{incident_id}: {kind}/{name} {_changed(changes)}", 200), ""]
    lines += [plain(f"Set {c.field} in {path} from {c.old} to {c.new}.") for c in changes]
    lines += ["", plain(f"Incident: {incident_id}"), "Proposed by Sardar, the ChaOps-AI incident commander, after approval."]
    return "\n".join(lines)


def _body(incident_id: str, kind: str, name: str, path: str, changes: Sequence[FieldChange],
          summary: Sequence[tuple[str, str]], target: GitOpsTarget) -> str:
    lines = [plain(f"Sardar proposes this change for incident {incident_id}."), "",
             plain(f"Object: {kind}/{name}"), plain(f"File: {path}")]
    lines += [plain(f"Change: {c.field} from {c.old} to {c.new}") for c in changes]
    lines += [plain(f"{label}: {value}") for label, value in summary]
    lines += ["", plain(f"Sardar does not change the cluster. A person merges this pull request, then "
                        f"{target.controller} syncs it."),
              "The lines above are copied from the incident's records as data."]
    return "\n".join(lines)
