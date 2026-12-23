from __future__ import annotations

import logging

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app.config import settings
from app.db.session import engine

logger = logging.getLogger("aether.health")
router = APIRouter(tags=["health"])


@router.get("/health")
async def health():
    return {"status": "ok", "version": settings.app_version, "app": settings.app_name}


@router.get("/health/live")
async def live():
    return {"status": "ok", "version": settings.app_version}


@router.get("/health/ready")
async def ready(response: Response):
    checks: dict[str, str] = {}
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        logger.exception("readiness database check failed")
        checks["database"] = "unavailable"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "ok" if all(value == "ok" for value in checks.values()) else "degraded",
        "version": settings.app_version,
        "checks": checks,
    }
