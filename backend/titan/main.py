"""Application factory. `uvicorn titan.main:app` serves the API and, when built, the web client."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, demo, runs
from .api import limit_body, router
from .config import get_settings
from .db import migrate, session_scope
from .security import install_log_redaction

log = logging.getLogger("titan")


@asynccontextmanager
async def lifespan(app: FastAPI):
    install_log_redaction()
    migrate()
    n = runs.recover_interrupted()
    with session_scope() as db:
        purged = demo.purge_old(db)
    log.info("TITAN %s ready (interrupted runs: %s, demo workspaces purged: %s)", __version__, n, purged)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="TITAN", version=__version__, lifespan=lifespan,
                  description="Maintenance window planner. Decision support only: no endpoint controls equipment.")
    app.middleware("http")(limit_body)
    app.include_router(router)
    dist = get_settings().frontend_dist
    if (dist / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(404, "Not found")
            f = (dist / path).resolve()
            if path and f.is_file() and dist.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
    return app


app = create_app()
