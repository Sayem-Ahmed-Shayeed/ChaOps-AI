"""GET /api/watch: the watcher's mode, last sweep, last result and open watch alerts. Owner: Tomal."""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app import watch

from ..store import get_store

router = APIRouter(tags=["watch"])


@router.get("/watch")
def watch_status(store: Store = Depends(get_store)) -> dict[str, Any]:
    return watch.snapshot(store) | {"webhook_configured": bool(os.environ.get("CHA_BAGAN_WEBHOOK_TOKEN"))}
