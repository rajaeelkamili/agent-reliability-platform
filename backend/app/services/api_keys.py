from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.keys import generate_api_key
from app.models.tenancy import ApiKey, Project, Tenant
from app.services.audit import Actor, record


async def tenant_and_project(
    db: AsyncSession, tenant_id: uuid.UUID, project_id: uuid.UUID | None
) -> tuple[Tenant, Project | None]:
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(404, "tenant not found")
    project = await db.get(Project, project_id) if project_id is not None else None
    if project is not None and project.tenant_id != tenant_id:
        project = None
    return tenant, project


async def create_key(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID | None,
    name: str,
    scopes: list[str],
    expires_in_days: int | None,
    audit_actor: Actor | None = None,
) -> tuple[ApiKey, str]:
    raw, prefix, digest = generate_api_key()
    expires_at = (
        datetime.now(UTC) + timedelta(days=expires_in_days) if expires_in_days else None
    )
    key = ApiKey(
        tenant_id=tenant_id,
        project_id=project_id,
        name=name,
        key_prefix=prefix,
        key_hash=digest,
        scopes=scopes,
        expires_at=expires_at,
    )
    db.add(key)
    await db.flush()
    if audit_actor is not None:
        await record(
            db,
            tenant_id=tenant_id,
            actor=audit_actor,
            action="api_key.created",
            resource_type="api_key",
            resource_id=key.id,
            metadata={
                "name": name,
                "scopes": list(scopes),
                "project_id": str(project_id) if project_id else None,
                "expires_in_days": expires_in_days,
            },
        )
    await db.commit()
    await db.refresh(key)
    return key, raw


async def get_tenant_key(db: AsyncSession, tenant_id: uuid.UUID, key_id: uuid.UUID) -> ApiKey:
    key = await db.get(ApiKey, key_id)
    if key is None or key.tenant_id != tenant_id:
        raise HTTPException(404, "API key not found")
    return key


async def revoke_key(
    db: AsyncSession, key: ApiKey, audit_actor: Actor | None = None
) -> ApiKey:
    if key.revoked_at is None:
        key.revoked_at = datetime.now(UTC)
        if audit_actor is not None:
            await record(
                db,
                tenant_id=key.tenant_id,
                actor=audit_actor,
                action="api_key.revoked",
                resource_type="api_key",
                resource_id=key.id,
                metadata={"name": key.name},
            )
        await db.commit()
        await db.refresh(key)
    return key


async def rotate_key(
    db: AsyncSession, key: ApiKey, audit_actor: Actor | None = None
) -> tuple[ApiKey, str]:
    """Revoke the old key and mint a replacement with the same name/scope/window."""
    raw, prefix, digest = generate_api_key()
    key.revoked_at = datetime.now(UTC)
    replacement = ApiKey(
        tenant_id=key.tenant_id,
        project_id=key.project_id,
        name=key.name,
        key_prefix=prefix,
        key_hash=digest,
        scopes=key.scopes,
        expires_at=key.expires_at,
    )
    db.add(replacement)
    await db.flush()
    if audit_actor is not None:
        await record(
            db,
            tenant_id=key.tenant_id,
            actor=audit_actor,
            action="api_key.rotated",
            resource_type="api_key",
            resource_id=replacement.id,
            metadata={"name": key.name, "revoked_key_id": str(key.id)},
        )
    await db.commit()
    await db.refresh(replacement)
    return replacement, raw


def key_status(key: ApiKey, *, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    if key.revoked_at is not None:
        return "revoked"
    if key.expires_at is not None and key.expires_at <= now:
        return "expired"
    return "active"
