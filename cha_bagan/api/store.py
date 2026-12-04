"""One Store per app, opened on first use. Owner: Tomal."""

from __future__ import annotations

from fastapi import Request

from cha_bagan.adapters.config_files import database_path
from cha_bagan.adapters.store.sqlite import Store


def get_store(request: Request) -> Store:
    state = request.app.state
    if state.store is None:
        state.store = Store(state.db_path or database_path())
    return state.store
