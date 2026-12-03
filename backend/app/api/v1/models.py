from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_admin, require_read
from app.core.pagination import PageParams, page_params
from app.db.session import get_db
from app.schemas.models import LLMModelCreate, LLMModelRead
from app.schemas.pagination import Page
from app.services import models as svc

router = APIRouter(prefix="/models", tags=["models"])


@router.get("", response_model=Page[LLMModelRead])
async def list_models(
    active_only: bool = Query(True),
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    await svc.seed_models(db, principal.tenant_id)
    items, total = await svc.list_models_page(
        db, principal.tenant_id, params, active_only=active_only
    )
    return Page(items=items, total=total, limit=params.limit, offset=params.offset)


@router.post("", response_model=LLMModelRead, status_code=201)
async def create_model(
    payload: LLMModelCreate,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await svc.create_model(db, principal.tenant_id, payload)


@router.get("/{model_id}", response_model=LLMModelRead)
async def get_model(
    model_id: uuid.UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    model = await svc.get_model(db, principal.tenant_id, model_id)
    if not model:
        raise HTTPException(404, "model not found")
    return model
