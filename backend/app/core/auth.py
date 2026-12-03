from __future__ import annotations

import hmac
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.keys import hash_api_key
from app.db.session import get_db, set_tenant_context
from app.models.tenancy import ApiKey, Tenant
from app.services.bootstrap import get_default_tenant_project


@dataclass(frozen=True, slots=True)
class Principal:
    tenant_id: uuid.UUID
    project_id: uuid.UUID | None
    api_key_id: uuid.UUID | None
    scopes: frozenset[str]
    is_bootstrap: bool = False


def has_scope(principal: Principal, scope: str) -> bool:
    return "admin" in principal.scopes or scope in principal.scopes


def _extract_key(request: Request) -> str | None:
    header = request.headers.get("authorization")
    if header and header.lower().startswith("bearer "):
        return header[7:].strip()
    value = request.headers.get(settings.api_key_header)
    return value.strip() if value else None


def _static_keys() -> list[str]:
    return [key.strip() for key in settings.api_keys.split(",") if key.strip()]


async def _bootstrap_principal(db: AsyncSession) -> Principal:
    tenant, project = await get_default_tenant_project(db)
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tenant bootstrap has not run",
        )
    principal = Principal(
        tenant_id=tenant.id,
        project_id=project.id if project else None,
        api_key_id=None,
        scopes=frozenset({"admin"}),
        is_bootstrap=True,
    )
    await set_tenant_context(db, principal.tenant_id)
    return principal


async def _principal_from_key(db: AsyncSession, raw: str) -> Principal | None:
    digest = hash_api_key(raw)
    key = (
        await db.execute(select(ApiKey).where(ApiKey.key_hash == digest))
    ).scalar_one_or_none()
    if key is None or key.revoked_at is not None:
        return None
    now = datetime.now(UTC)
    if key.expires_at is not None and key.expires_at <= now:
        return None
    tenant = await db.get(Tenant, key.tenant_id)
    if tenant is None or not tenant.is_active:
        return None
    if key.last_used_at is None or key.last_used_at < now - timedelta(minutes=5):
        key.last_used_at = now
        await db.commit()
    principal = Principal(
        tenant_id=key.tenant_id,
        project_id=key.project_id,
        api_key_id=key.id,
        scopes=frozenset(key.scopes or []),
    )
    await set_tenant_context(db, principal.tenant_id)
    return principal


async def get_principal(
    request: Request, db: AsyncSession = Depends(get_db)
) -> Principal:
    raw = _extract_key(request)
    if raw:
        principal = await _principal_from_key(db, raw)
        if principal is not None:
            return principal
        for static in _static_keys():
            if hmac.compare_digest(raw, static):
                return await _bootstrap_principal(db)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if settings.auth_required:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await _bootstrap_principal(db)


def require_scope(scope: str):
    async def dependency(principal: Principal = Depends(get_principal)) -> Principal:
        if not has_scope(principal, scope):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"API key is missing required scope: {scope}",
            )
        return principal

    return dependency


require_read = require_scope("read")
require_ingest = require_scope("ingest")
require_admin = require_scope("admin")
