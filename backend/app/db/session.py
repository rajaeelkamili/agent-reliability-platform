from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings

_engine_options: dict = {"echo": settings.debug, "pool_pre_ping": True}
if settings.environment == "test":
    # Tests run one event loop per test; pooled asyncpg connections cannot cross loops.
    _engine_options["poolclass"] = NullPool

engine = create_async_engine(settings.database_url, **_engine_options)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db() -> AsyncSession:  # type: ignore[override]
    async with SessionLocal() as session:
        yield session
