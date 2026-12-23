import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_read
from app.db.session import get_db
from app.schemas.analytics import AnalyticsSummary, Network, Overview, RCAReport, RunRow
from app.services import analytics as svc
from app.services import network as network_svc
from app.services import overview as overview_svc
from app.services import rca as rca_svc

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummary)
async def summary(
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    return await svc.summary(db, principal.tenant_id)


@router.get("/overview", response_model=Overview)
async def overview(
    window: Literal["24h", "7d", "30d"] = Query("24h"),
    agent: str | None = Query(None, max_length=255),
    step: str | None = Query(None, max_length=255),
    until: AwareDatetime | None = Query(None),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    return await overview_svc.overview(
        db, principal.tenant_id, window, agent=agent, step=step, until=until
    )


@router.get("/network", response_model=Network)
async def network(
    window: Literal["24h", "7d", "30d"] = Query("24h"),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    return await network_svc.network(db, principal.tenant_id, window)


@router.get("/runs", response_model=list[RunRow])
async def runs(
    window: Literal["24h", "7d", "30d"] = Query("24h"),
    agent: str | None = Query(None, max_length=255),
    step: str | None = Query(None, max_length=255),
    failed_only: bool = Query(False),
    until: AwareDatetime | None = Query(None),
    limit: int = Query(50, ge=1, le=100),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    return await network_svc.runs(
        db,
        principal.tenant_id,
        window,
        agent=agent,
        step=step,
        failed_only=failed_only,
        until=until,
        limit=limit,
    )


@router.get("/rca", response_model=RCAReport)
async def rca(
    trace_id: str | None = Query(None),
    window_hours: int = Query(24, ge=1, le=720),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    parsed: uuid.UUID | None = None
    if trace_id:
        try:
            parsed = uuid.UUID(trace_id)
        except ValueError as exc:
            raise HTTPException(422, "trace_id must be a UUID") from exc
    try:
        return await rca_svc.report(
            db,
            principal.tenant_id,
            window_hours=window_hours,
            trace_id=parsed,
        )
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
