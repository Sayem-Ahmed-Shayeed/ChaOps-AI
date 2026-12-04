"""Shared by every test folder."""

from __future__ import annotations

import os

import pytest

from cha_bagan.adapters.git_remediation import github
from cha_bagan.adapters.resilience import reset_breakers

# Set but empty for the whole session, so neither the environment nor this laptop's .env makes a test
# publish to GitHub. A test that sets it with monkeypatch gets "" back afterwards.
os.environ[github.REPO_ENV] = ""


@pytest.fixture(autouse=True)
def _fresh_resilience():
    """Breakers, bulkheads and retry budgets live for the whole process: each test starts with none."""
    reset_breakers()
    yield
    reset_breakers()
