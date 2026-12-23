from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_admin, require_read
from app.core.pagination import PageParams, page_params
from app.db.session import get_db
from app.schemas.evaluations import FailureRead
from app.schemas.pagination import Page
from app.services import failures as svc

router = APIRouter(prefix="/failures", tags=["failures"])


@router.get("", response_model=Page[FailureRead])
async def list_failures(
    type: str | None = Query(None),
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    items, total = await svc.list_failures_page(db, principal.tenant_id, params, type)
    return Page(items=items, total=total, limit=params.limit, offset=params.offset)


@router.post("/detect-all")
async def detect_all(
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    found = await svc.detect_all(db, principal.tenant_id)
    return {"detected": len(found)}
