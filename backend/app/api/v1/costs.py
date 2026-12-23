from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_admin, require_read
from app.core.pagination import PageParams, page_params
from app.db.session import get_db
from app.schemas.costs import CostRecommendationRead
from app.schemas.pagination import Page
from app.services import costs as svc

router = APIRouter(prefix="/costs", tags=["costs"])


@router.post("/recommendations/generate", response_model=list[CostRecommendationRead])
async def generate(
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await svc.generate_recommendations(db, principal.tenant_id)


@router.get("/recommendations", response_model=Page[CostRecommendationRead])
async def list_recommendations(
    status: str | None = Query(None),
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    items, total = await svc.list_recommendations_page(
        db, principal.tenant_id, params, status
    )
    return Page(items=items, total=total, limit=params.limit, offset=params.offset)
