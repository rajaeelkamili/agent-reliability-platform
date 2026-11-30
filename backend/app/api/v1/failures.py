from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_admin, require_read
from app.db.session import get_db
from app.schemas.evaluations import FailureRead
from app.services import failures as svc

router = APIRouter(prefix="/failures", tags=["failures"])


@router.get("", response_model=list[FailureRead])
async def list_failures(
    type: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    return await svc.list_failures(db, principal.tenant_id, type, limit)


@router.post("/detect-all")
async def detect_all(
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    found = await svc.detect_all(db, principal.tenant_id)
    return {"detected": len(found)}
