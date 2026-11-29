from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.models import LLMModelCreate, LLMModelRead
from app.services import models as svc

router = APIRouter(prefix="/models", tags=["models"])


@router.get("", response_model=list[LLMModelRead])
async def list_models(active_only: bool = Query(True), db: AsyncSession = Depends(get_db)):
    await svc.seed_models(db)
    return await svc.list_models(db, active_only=active_only)


@router.post("", response_model=LLMModelRead, status_code=201)
async def create_model(payload: LLMModelCreate, db: AsyncSession = Depends(get_db)):
    return await svc.create_model(db, payload)


@router.get("/{model_id}", response_model=LLMModelRead)
async def get_model(model_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    m = await svc.get_model(db, model_id)
    if not m:
        raise HTTPException(404, "model not found")
    return m
