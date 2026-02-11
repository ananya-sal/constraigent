"""FastAPI application entry point.

Mounts the dashboard API and provides health check endpoints.
In production, separate deployable units would run as independent services;
for V0 this single app serves the dashboard API and meeting orchestrator.
"""

from __future__ import annotations

import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.common.auth import validate_auth_config
from src.dashboard.routes import router as dashboard_router

# ---------------------------------------------------------------------------
# Logging config — CRITICAL: no raw transcript content in logs
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)

# Suppress overly verbose loggers
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Application factory
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="Constraint Agent API",
        description="Teams 1:1 meeting assistant — organizational constraint analytics",
        version="0.1.0",
    )

    # CORS (configurable via CORS_ORIGINS env var)
    cors_origins = os.environ.get(
        "CORS_ORIGINS", "http://localhost:3000,http://localhost:5173"
    ).split(",")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in cors_origins],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Validate auth configuration
    validate_auth_config()

    # Mount routers
    app.include_router(dashboard_router)

    @app.get("/health")
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
