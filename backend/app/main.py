from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app

from app.api.v1 import api_router
from app.config import settings
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.protection import BodySizeLimitMiddleware, RateLimitMiddleware
from app.core.telemetry import instrument_fastapi, instrument_sqlalchemy, setup_telemetry
from app.db.session import SessionLocal, engine
from app.services.bootstrap import ensure_bootstrap

configure_logging()
logger = logging.getLogger("aether")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_telemetry()
    instrument_sqlalchemy(engine)
    instrument_fastapi(app)
    async with SessionLocal() as db:
        await ensure_bootstrap(db)
    logger.info("startup complete", extra={"version": settings.app_version})
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "AETHER is an observability, evaluation, reliability and cost optimization "
        "control plane for AI agents and LLM applications."
    ),
    lifespan=lifespan,
)

origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
allow_credentials = "*" not in origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    BodySizeLimitMiddleware,
    max_bytes=settings.max_payload_bytes,
)
app.add_middleware(
    RateLimitMiddleware,
    enabled=settings.rate_limit_enabled,
    requests=settings.rate_limit_requests,
    window_seconds=settings.rate_limit_window_seconds,
    api_key_header=settings.api_key_header,
)
app.add_middleware(RequestContextMiddleware)
install_error_handlers(app)

if settings.prometheus_enabled:
    app.mount("/metrics", make_asgi_app())

app.include_router(api_router)


@app.get("/")
async def root():
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "docs": "/docs",
        "health": "/api/v1/health/ready",
    }
