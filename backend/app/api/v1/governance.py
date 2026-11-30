from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_admin, require_read
from app.db.session import get_db
from app.schemas.governance import (
    BudgetCreate,
    BudgetRead,
    BudgetStatus,
    SLOCreate,
    SLORead,
    SLOStatus,
)
from app.services import governance as svc

router = APIRouter(tags=["governance"])


@router.post("/slos", response_model=SLORead, status_code=201)
async def create_slo(
    payload: SLOCreate,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await svc.create_slo(db, principal.tenant_id, payload.model_dump())
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "an SLO with that name already exists") from exc


@router.get("/slos", response_model=list[SLORead])
async def list_slos(
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    return await svc.list_slos(db, principal.tenant_id)


@router.get("/slos/status", response_model=list[SLOStatus])
async def slo_statuses(
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    return [
        await svc.slo_status(db, principal.tenant_id, slo)
        for slo in await svc.list_slos(db, principal.tenant_id)
    ]


@router.post("/budgets", response_model=BudgetRead, status_code=201)
async def create_budget(
    payload: BudgetCreate,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    data = payload.model_dump()
    if data["project_id"] is None:
        data["project_id"] = principal.project_id
    try:
        return await svc.create_budget(db, principal.tenant_id, data)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "a budget with that name already exists") from exc


@router.get("/budgets", response_model=list[BudgetRead])
async def list_budgets(
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    return await svc.list_budgets(db, principal.tenant_id)


@router.get("/budgets/status", response_model=list[BudgetStatus])
async def budget_statuses(
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    return [
        await svc.budget_status(db, principal.tenant_id, budget)
        for budget in await svc.list_budgets(db, principal.tenant_id)
    ]
