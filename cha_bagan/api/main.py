"""The FastAPI app (PLAN.md section 7). Owner: Tomal.

Run it from the repo root:  make api   (uvicorn cha_bagan.api.main:app --port 8001)
Add a route module in routes/ and include it below. Every route lives under /api.
"""

from __future__ import annotations

from fastapi import FastAPI

from cha_bagan import __version__

from .errors import install_error_handlers
from .routes import platform, scenarios


def create_app() -> FastAPI:
    app = FastAPI(
        title="ChaOps-AI: CHA-BAGAN OPS AI",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    install_error_handlers(app)
    for module in (platform, scenarios):
        app.include_router(module.router, prefix="/api")
    return app


app = create_app()
