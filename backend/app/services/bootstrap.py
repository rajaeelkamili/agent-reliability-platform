from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.keys import hash_api_key, key_prefix
from app.db.session import set_tenant_context
from app.models.tenancy import ApiKey, Project, Tenant
from app.services import models as model_svc

logger = logging.getLogger("aether.bootstrap")


async def get_default_tenant_project(
    db: AsyncSession,
) -> tuple[Tenant | None, Project | None]:
    tenant = (
        await db.execute(select(Tenant).where(Tenant.slug == settings.bootstrap_tenant_slug))
    ).scalar_one_or_none()
    if tenant is None:
        return None, None
    project = (
        await db.execute(
            select(Project).where(
                Project.tenant_id == tenant.id,
                Project.slug == settings.bootstrap_project_slug,
            )
        )
    ).scalar_one_or_none()
    return tenant, project


async def ensure_bootstrap(db: AsyncSession) -> tuple[Tenant, Project]:
    """Idempotently create the bootstrap tenant, project, model registry and API key."""
    tenant, project = await get_default_tenant_project(db)
    if tenant is None:
        tenant = Tenant(
            name=settings.bootstrap_tenant_name,
            slug=settings.bootstrap_tenant_slug,
        )
        db.add(tenant)
        await db.flush()
    if project is None:
        project = Project(
            tenant_id=tenant.id,
            name=settings.bootstrap_project_name,
            slug=settings.bootstrap_project_slug,
        )
        db.add(project)
    await db.commit()
    await db.refresh(tenant)
    await db.refresh(project)

    # Seeding writes tenant-scoped rows, which RLS constrains for the runtime role.
    await set_tenant_context(db, tenant.id)
    await model_svc.seed_models(db, tenant.id)

    if settings.bootstrap_api_key:
        digest = hash_api_key(settings.bootstrap_api_key)
        existing = (
            await db.execute(select(ApiKey).where(ApiKey.key_hash == digest))
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                ApiKey(
                    tenant_id=tenant.id,
                    project_id=project.id,
                    name="bootstrap",
                    key_prefix=key_prefix(settings.bootstrap_api_key),
                    key_hash=digest,
                    scopes=["admin"],
                )
            )
            await db.commit()

    logger.info(
        "bootstrap ready",
        extra={"tenant": tenant.slug, "project": project.slug},
    )
    return tenant, project
