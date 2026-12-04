"""The after-fix platform check passes on the shipped files and fails when the platform breaks a rule."""

from __future__ import annotations

import pytest

from cha_bagan.adapters.fixtures.catalog import list_scenarios
from cha_bagan.app import commands
from cha_bagan.scorecard import platform


def _file_with_a_held_fix(outcome="approved by a human"):
    """A corrected Part I file whose run shows `outcome`. Found by running each file, never by its letter."""
    for info in list_scenarios():
        if info.part == "part1" and info.reading == "corrected":
            ok, text = platform.verify_after_fix(info)
            if outcome in text:
                return info, ok, text
    pytest.skip(f"no file shows {outcome!r}")


def test_a_held_fix_runs_once_is_verified_and_closed():
    _, ok, text = _file_with_a_held_fix()
    assert ok, text
    assert "ran once" in text and "verified (simulated)" in text


def test_it_fails_when_the_approved_action_never_runs(monkeypatch):
    info, _, _ = _file_with_a_held_fix()
    monkeypatch.setattr(platform, "process_next_action", lambda store: False)

    ok, text = platform.verify_after_fix(info)

    assert not ok
    assert "ran 0 times" in text and "no verification" in text


def test_it_fails_when_a_recovery_cannot_be_closed(monkeypatch):
    info, _, _ = _file_with_a_held_fix("recovered, closed by a human")
    monkeypatch.setattr(commands, "close", lambda *args: None)

    ok, text = platform.verify_after_fix(info)

    assert not ok
    assert "could not be closed" in text


def test_a_fix_that_makes_it_worse_escalates_without_a_retry():
    _, ok, text = _file_with_a_held_fix("did not recover")
    assert ok, text
    assert "escalated, no retry" in text
