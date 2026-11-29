from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.routing import RoutingRequest, RoutingDecisionRead
from app.services import routing as svc

router = APIRouter(prefix="/routing", tags=["routing"])


@router.post("/decide", response_model=RoutingDecisionRead)
async def decide(payload: RoutingRequest, db: AsyncSession = Depends(get_db)):
    return await svc.route(db, payload)


@router.get("/decisions", response_model=list[RoutingDecisionRead])
async def list_decisions(db: AsyncSession = Depends(get_db)):
    return await svc.list_decisions(db)
