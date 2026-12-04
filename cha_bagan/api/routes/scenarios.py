"""The scenario catalogue. Owner: Tomal."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter

from cha_bagan.adapters.fixtures.catalog import list_scenarios

router = APIRouter(tags=["scenarios"])


@router.get("/scenarios")
def scenarios() -> list[dict[str, Any]]:
    """Every scenario file found in the fixture set."""
    return [asdict(info) for info in list_scenarios()]
