from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings

_engine_options: dict = {"echo": settings.debug, "pool_pre_ping": True}
if settings.environment == "test":
    # Tests run one event loop per test; pooled asyncpg connections cannot cross loops.
    _engine_options["poolclass"] = NullPool

# Runtime traffic uses the non-owner role when configured so row-level security
# applies. Alembic keeps using DATABASE_URL (the owner) for migrations.
runtime_url = settings.database_app_url or settings.database_url
engine = create_async_engine(runtime_url, **_engine_options)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

_TENANT_SETTING = text("SELECT set_config('app.tenant_id', :tenant_id, false)")


async def set_tenant_context(session: AsyncSession, tenant_id: uuid.UUID | None) -> None:
    """Set the RLS tenant for this connection.

    Session-level (not transaction-local) because services commit mid-request and
    the value must survive those commits. `get_db` clears it before and after each
    request so a pooled connection cannot leak one tenant into the next request.
    """
    await session.execute(_TENANT_SETTING, {"tenant_id": str(tenant_id) if tenant_id else ""})


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        await set_tenant_context(session, None)
        try:
            yield session
        finally:
            try:
                await set_tenant_context(session, None)
            except Exception:  # pragma: no cover - best effort on a broken connection
                pass
