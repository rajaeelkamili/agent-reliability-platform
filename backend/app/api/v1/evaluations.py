from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.evaluations import EvalDatasetCreate, EvalDatasetRead, EvalItemCreate, EvalRunCreate, EvalRunRead
from app.services import evaluation as svc
from app.models.entities import EvalDataset, EvalItem, EvalRun

router = APIRouter(prefix="/evaluations", tags=["evaluations"])


@router.post("/datasets", response_model=EvalDatasetRead, status_code=201)
async def create_dataset(payload: EvalDatasetCreate, db: AsyncSession = Depends(get_db)):
    ds = EvalDataset(**payload.model_dump())
    db.add(ds)
    await db.commit()
    await db.refresh(ds)
    return ds


@router.get("/datasets", response_model=list[EvalDatasetRead])
async def list_datasets(db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(EvalDataset).order_by(EvalDataset.created_at.desc()))
    return list(res.scalars().all())


@router.post("/datasets/{dataset_id}/items", status_code=201)
async def add_item(dataset_id: uuid.UUID, payload: EvalItemCreate, db: AsyncSession = Depends(get_db)):
    item = EvalItem(dataset_id=dataset_id, input=payload.input, expected=payload.expected, metadata_=payload.metadata)
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return {"id": str(item.id)}


@router.post("/runs", response_model=EvalRunRead, status_code=201)
async def create_run(payload: EvalRunCreate, db: AsyncSession = Depends(get_db)):
    return await svc.create_run(db, payload.dataset_id, payload.model_id, payload.config)


@router.post("/runs/{run_id}/execute", response_model=EvalRunRead)
async def execute_run(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    try:
        run = await svc.run_eval(db, run_id)
    except Exception as e:
        raise HTTPException(500, str(e))
    return run


@router.get("/runs", response_model=list[EvalRunRead])
async def list_runs(db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(EvalRun).order_by(EvalRun.created_at.desc()))
    return list(res.scalars().all())
