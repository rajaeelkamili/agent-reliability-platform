from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import Principal, require_admin, require_read
from app.core.pagination import PageParams, fetch_page, page_params
from app.db.session import get_db
from app.models.tenancy import ApiKey
from app.schemas.auth import (
    ApiKeyCreate,
    ApiKeyCreated,
    ApiKeyRead,
    CurrentPrincipalRead,
)
from app.schemas.pagination import Page
from app.services import api_keys as svc
from app.services.audit import actor_from

router = APIRouter(prefix="/auth", tags=["auth"])


def _read(key: ApiKey) -> ApiKeyRead:
    item = ApiKeyRead.model_validate(key)
    item.status = svc.key_status(key)
    return item


def _created(key: ApiKey, raw: str) -> ApiKeyCreated:
    base = _read(key)
    return ApiKeyCreated(**base.model_dump(), key=raw)


@router.get("/me", response_model=CurrentPrincipalRead)
async def current_principal(
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    tenant, project = await svc.tenant_and_project(db, principal.tenant_id, principal.project_id)
    return CurrentPrincipalRead(
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        tenant_slug=tenant.slug,
        project_id=project.id if project else None,
        project_name=project.name if project else None,
        project_slug=project.slug if project else None,
        api_key_id=principal.api_key_id,
        scopes=sorted(principal.scopes),
        is_bootstrap=principal.is_bootstrap,
        auth_required=settings.auth_required,
    )


@router.get("/keys", response_model=Page[ApiKeyRead])
async def list_keys(
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(ApiKey)
        .where(ApiKey.tenant_id == principal.tenant_id)
        .order_by(ApiKey.created_at.desc())
    )
    items, total = await fetch_page(db, stmt, params)
    return Page(
        items=[_read(key) for key in items],
        total=total,
        limit=params.limit,
        offset=params.offset,
    )


@router.post("/keys", response_model=ApiKeyCreated, status_code=201)
async def create_key(
    payload: ApiKeyCreate,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    scopes: list[str] = sorted(set(payload.scopes))
    if "admin" not in principal.scopes:
        raise HTTPException(403, "only an admin key can create API keys")
    key, raw = await svc.create_key(
        db,
        tenant_id=principal.tenant_id,
        project_id=principal.project_id,
        name=payload.name,
        scopes=scopes,
        expires_in_days=payload.expires_in_days,
        audit_actor=actor_from(principal),
    )
    return _created(key, raw)


@router.delete("/keys/{key_id}", response_model=ApiKeyRead)
async def revoke_key(
    key_id: uuid.UUID,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    key = await svc.get_tenant_key(db, principal.tenant_id, key_id)
    key = await svc.revoke_key(db, key, audit_actor=actor_from(principal))
    return _read(key)


@router.post("/keys/{key_id}/rotate", response_model=ApiKeyCreated, status_code=201)
async def rotate_key(
    key_id: uuid.UUID,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    key = await svc.get_tenant_key(db, principal.tenant_id, key_id)
    if key.revoked_at is not None:
        raise HTTPException(409, "API key is already revoked")
    replacement, raw = await svc.rotate_key(db, key, audit_actor=actor_from(principal))
    return _created(replacement, raw)
