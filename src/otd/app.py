"""FastAPI application factory."""
from __future__ import annotations

from typing import Callable, Optional

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from otd.config import Settings
from otd.db import check_database


def create_app(settings: Settings, db_check: Optional[Callable[[], bool]] = None) -> FastAPI:
    app = FastAPI(title="OTD Work Management Platform (prototype)")
    app.state.settings = settings
    check = db_check or (lambda: check_database(settings, role="app"))

    @app.get("/health")
    def health():
        db_up = bool(check())
        if db_up:
            return {"status": "ok", "database": "up"}
        return JSONResponse(status_code=503, content={"status": "degraded", "database": "down"})

    return app
