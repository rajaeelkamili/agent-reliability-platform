from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.models import BenchmarkRunCreate, BenchmarkRunRead, BenchmarkResultRead
from app.services import benchmarking as svc
from app.services import models as model_svc

router = APIRouter(prefix="/benchmarks", tags=["benchmarks"])


@router.post("/runs", response_model=BenchmarkRunRead, status_code=201)
async def create_run(payload: BenchmarkRunCreate, db: AsyncSession = Depends(get_db)):
    # resolve model ids if not provided: use all active
    model_ids = payload.config.get("model_ids") if payload.config else None
    if not model_ids:
        models = await model_svc.list_models(db)
        model_ids = [str(m.id) for m in models[:4]]
    run = await svc.create_run(db, payload.name, payload.dataset, model_ids, payload.config)
    return run


@router.post("/runs/{run_id}/execute", response_model=BenchmarkRunRead)
async def execute_run(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    try:
        run = await svc.run_benchmark(db, run_id)
    except Exception as e:
        raise HTTPException(500, str(e))
    return run


@router.get("/runs", response_model=list[BenchmarkRunRead])
async def list_runs(db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select
    from app.models.entities import BenchmarkRun
    res = await db.execute(select(BenchmarkRun).order_by(BenchmarkRun.created_at.desc()))
    return list(res.scalars().all())


@router.get("/runs/{run_id}/results", response_model=list[BenchmarkResultRead])
async def results(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select
    from app.models.entities import BenchmarkResult
    res = await db.execute(select(BenchmarkResult).where(BenchmarkResult.run_id == run_id))
    return list(res.scalars().all())
