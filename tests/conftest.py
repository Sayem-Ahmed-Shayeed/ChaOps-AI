"""Shared by every test folder."""

from __future__ import annotations

import pytest

from cha_bagan.adapters.resilience import reset_breakers


@pytest.fixture(autouse=True)
def _fresh_resilience():
    """Breakers, bulkheads and retry budgets live for the whole process: each test starts with none."""
    reset_breakers()
    yield
    reset_breakers()
