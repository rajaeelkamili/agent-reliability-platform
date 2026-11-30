from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_admin, require_read
from app.db.session import get_db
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


@router.get("/decisions", response_model=list[RoutingDecisionRead])
async def list_decisions(
    limit: int = Query(50, ge=1, le=500),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    return await svc.list_decisions(db, principal.tenant_id, limit)
