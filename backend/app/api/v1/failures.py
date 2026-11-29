from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.evaluations import FailureRead
from app.services import failures as svc

router = APIRouter(prefix="/failures", tags=["failures"])


@router.get("", response_model=list[FailureRead])
async def list_failures(type: str | None = Query(None), limit: int = Query(100), db: AsyncSession = Depends(get_db)):
    return await svc.list_failures(db, type, limit)


@router.post("/detect-all")
async def detect_all(db: AsyncSession = Depends(get_db)):
    found = await svc.detect_all(db)
    return {"detected": len(found)}
