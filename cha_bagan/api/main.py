"""The FastAPI app (PLAN.md section 7). Owner: Tomal.

Run it from the repo root:  make api   (uvicorn cha_bagan.api.main:app --port 8001)
Add a route module in routes/ and include it below. Every route lives under /api.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI

from cha_bagan import __version__

from . import telemetry
from .errors import install_error_handlers
from .routes import (
    alerts_webhook,
    catalog,
    commands,
    incidents,
    judge,
    notifications,
    observations,
    platform,
    platform_status,
    runs,
    scenarios,
    scorecard,
    settings,
    texts,
    watch,
)
from .routes.chat import router as chat_router


def create_app(db_path: Path | None = None) -> FastAPI:
    app = FastAPI(
        title="ChaOps-AI: CHA-BAGAN OPS AI",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.db_path = db_path
    app.state.store = None  # opened on first use, see store.py
    install_error_handlers(app)
    telemetry.install(app)
    for module in (
        platform, platform_status, scenarios, runs, incidents, settings, observations, commands, scorecard, judge, texts,
        notifications, catalog, alerts_webhook, watch,
    ):
        app.include_router(module.router, prefix="/api")
    app.include_router(chat_router, prefix="/api")  # Ask Sardar, read-only
    return app


app = create_app()
