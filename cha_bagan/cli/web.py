"""The API with the built web app on the same port, for `sardar up`.

The API is the unchanged `create_app()`; this only adds the web app's files. The web app uses browser
URLs (/incidents/INC-0001), so any GET outside /api that is not a file gets index.html.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from cha_bagan.api.main import create_app
from cha_bagan.paths import WEB_DIST_DIR


def with_web(app: FastAPI, dist: Path = WEB_DIST_DIR) -> FastAPI:
    index = dist / "index.html"
    if not index.is_file():
        return app
    root = dist.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="not found")
        wanted = (root / path).resolve()
        if path and wanted.is_file() and wanted.is_relative_to(root):
            return FileResponse(wanted)
        return FileResponse(index)

    return app


def create() -> FastAPI:
    """The factory uvicorn calls: `uvicorn --factory cha_bagan.cli.web:create`."""
    return with_web(create_app())
