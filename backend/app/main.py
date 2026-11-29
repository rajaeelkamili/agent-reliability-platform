from __future__ import annotations

import logging

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app

from app.config import settings
from app.core.logging import configure_logging
from app.core.telemetry import setup_telemetry, instrument_fastapi, instrument_sqlalchemy
from app.db.base import Base
from app.db.session import engine
from app.models import *  # noqa: F401,F403
from app.api.v1 import api_router

configure_logging()
logger = logging.getLogger("arp")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_telemetry()
    instrument_sqlalchemy(engine)
    instrument_fastapi(app)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    from app.db.session import SessionLocal
    from app.services import models as model_svc
    async with SessionLocal() as db:
        await model_svc.seed_models(db)
    logger.info("startup complete")
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)

# CORS
origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()] if settings.cors_origins != "*" else ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Prometheus metrics endpoint
if settings.prometheus_enabled:
    metrics_app = make_asgi_app()
    app.mount("/metrics", metrics_app)

app.include_router(api_router)


@app.get("/")
async def root():
    return {"name": settings.app_name, "version": settings.app_version, "docs": "/docs"}
