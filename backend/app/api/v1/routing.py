from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_admin, require_read
from app.core.pagination import PageParams, page_params
from app.db.session import get_db
from app.schemas.pagination import Page
from app.schemas.routing import RoutingDecisionRead, RoutingRequest
from app.services import routing as svc

router = APIRouter(prefix="/routing", tags=["routing"])


@router.post("/decide", response_model=RoutingDecisionRead)
async def decide(
    payload: RoutingRequest,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await svc.route(db, principal.tenant_id, payload, principal.project_id)


@router.get("/decisions", response_model=Page[RoutingDecisionRead])
async def list_decisions(
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    items, total = await svc.list_decisions_page(db, principal.tenant_id, params)
    return Page(items=items, total=total, limit=params.limit, offset=params.offset)
