"""Publish an incident's config repository to GitHub, and open the real pull request (R11).

Opt-in: set CHA_BAGAN_GITHUB_REPO=owner/name, in the environment or in the repo's .env. git and the
pull request use the gh command's login, so no token is ever read, stored or logged here.

Each incident's local repository has its own history, so on GitHub it lives under its own branch
prefix, the local folder's name: `<prefix>/main` is the config before and after the fix, and
`<prefix>/cha-bagan/...` is a fix's pull request branch. Nothing is ever force-pushed.

This runs after the fix is committed in the database, never inside its transaction. A GitHub
problem never undoes or blocks a fix: the local repository stays the record, and the incident's
history says what was not published and why. A circuit breaker per repository stops calling GitHub
after 3 failures in a row, so an offline laptop does not wait 40 s on every fix.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from cha_bagan.adapters.resilience import breaker_for
from cha_bagan.paths import dotenv_value

REPO_ENV = "CHA_BAGAN_GITHUB_REPO"
_SLUG = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_REF = re.compile(r"^[A-Za-z0-9._/^-]+$")
TIMEOUT_S = 40


class GitHubError(RuntimeError):
    """GitHub did not take a push or a pull request."""


def configured() -> str | None:
    """The owner/name in CHA_BAGAN_GITHUB_REPO (the environment, else the repo's .env), or None: publishing is off.

    Set in the environment, even empty, it wins over .env. The tests set it empty, so they never publish.
    """
    slug = os.environ[REPO_ENV].strip() if REPO_ENV in os.environ else dotenv_value(REPO_ENV)
    return slug if _SLUG.fullmatch(slug) else None


@dataclass
class GitHubMirror:
    slug: str  # owner/name
    root: Path  # the incident's local repository
    prefix: str  # the branch prefix for this incident on GitHub

    def __post_init__(self) -> None:
        gh = shutil.which("gh")
        if gh is None:
            raise GitHubError("the gh command is not installed")
        self.gh = gh
        if not _REF.fullmatch(self.prefix):
            raise GitHubError(f"{self.prefix!r} cannot be a branch prefix")

    @property
    def web(self) -> str:
        return f"https://github.com/{self.slug}"

    def branch(self, name: str) -> str:
        return f"{self.prefix}/{name}"

    def push(self, local: str, name: str) -> None:
        """Make `<prefix>/<name>` on GitHub point at the local revision `local`. Fast-forward only."""
        if not _REF.fullmatch(local) or not _REF.fullmatch(name):
            raise GitHubError(f"{local!r} or {name!r} is not a plain revision")
        self._run(
            ["git", "-C", str(self.root), "-c", f"core.hooksPath={os.devnull}", "-c", "credential.helper=",
             "-c", f"credential.helper=!{self.gh} auth git-credential",
             "push", "-q", f"{self.web}.git", f"{local}:refs/heads/{self.branch(name)}"],
            what="git push",
        )

    def open_pr(self, base: str, head: str, title: str, body: str) -> str:
        """The pull request from `<prefix>/<head>` into `<prefix>/<base>`: an existing one, else a new one."""
        found = self._run(
            [self.gh, "pr", "list", "--repo", self.slug, "--head", self.branch(head), "--state", "all",
             "--json", "url", "--jq", ".[0].url // empty"],
            what="gh pr list",
        ).strip()
        if found:
            return found
        return self._run(
            [self.gh, "pr", "create", "--repo", self.slug, "--base", self.branch(base), "--head", self.branch(head),
             "--title", title[:250], "--body-file", "-"],
            what="gh pr create", stdin=body,
        ).strip().splitlines()[-1]

    def _run(self, args: list[str], *, what: str, stdin: str | None = None) -> str:
        breaker = breaker_for(f"github@{self.slug}")
        if not breaker.allow():
            raise GitHubError(f"{what} skipped: GitHub failed 3 times in a row, the next try is within a minute")
        try:
            out = self._call(args, what=what, stdin=stdin)
        except GitHubError:
            breaker.record_failure()
            raise
        breaker.record_success()
        return out

    def _call(self, args: list[str], *, what: str, stdin: str | None) -> str:
        env = os.environ | {"GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"}
        try:
            done = subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=TIMEOUT_S, env=env)
        except subprocess.TimeoutExpired:
            raise GitHubError(f"{what} did not finish within {TIMEOUT_S} s") from None
        except OSError as exc:
            raise GitHubError(f"{what} could not start: {exc}") from None
        if done.returncode:
            detail = " ".join((done.stderr or done.stdout).split())[:200]
            raise GitHubError(f"{what} failed: {detail}")
        return done.stdout
