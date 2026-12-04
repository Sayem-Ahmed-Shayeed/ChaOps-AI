"""API tests never call the real model: the llm adapter behaves as if it were unreachable."""

from __future__ import annotations

import pytest

from cha_bagan.app import investigate
from cha_bagan.core.ports import ReasoningUnavailable


class _Unreachable:
    name = "llm"

    def complete(self, request):
        raise ReasoningUnavailable("no model in tests")


@pytest.fixture(autouse=True)
def no_real_model(monkeypatch):
    real = investigate.make_reasoning

    def make(config, **kwargs):
        return _Unreachable() if config.adapter == "llm" else real(config, **kwargs)

    monkeypatch.setattr(investigate, "make_reasoning", make)
