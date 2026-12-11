"""Single-service deployment entrypoint (Railway, Docker): the API plus the built web app.

``uvicorn app.deploy:app`` serves the same API as ``app.main:app`` and, when the web app has been
built (``frontend/dist``, or ``RG_FRONTEND_DIST``), the React app from the same origin, so the
browser needs no CORS and no API base URL. ``GET /healthz`` is the platform health check.
Local development keeps using ``app.main:app`` with the Vite dev server.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.main import create_app

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
RESERVED_PREFIXES = ("api/", "docs", "openapi.json", "healthz")


def frontend_dist() -> Path:
    configured = os.environ.get("RG_FRONTEND_DIST")
    return Path(configured).resolve() if configured else REPOSITORY_ROOT / "frontend" / "dist"


app = create_app()


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict[str, str]:
    return {"status": "ok"}


_DIST = frontend_dist()
if (_DIST / "index.html").is_file():
    if (_DIST / "assets").is_dir():
        # Vite fingerprints every file under assets/ (hashed names).
        app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def web_app(full_path: str) -> FileResponse:
        if full_path.startswith(RESERVED_PREFIXES):
            raise HTTPException(404, "not found")
        if full_path:
            candidate = (_DIST / full_path).resolve()
            if candidate.is_relative_to(_DIST.resolve()) and candidate.is_file():
                return FileResponse(candidate)
        # Client-side routes get the app shell; it must not be cached across deploys.
        return FileResponse(_DIST / "index.html", headers={"Cache-Control": "no-cache"})
