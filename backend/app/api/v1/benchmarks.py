from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import Principal, require_admin, require_read
from app.core.pagination import PageParams, fetch_page, page_params
from app.db.session import get_db
from app.models.entities import BenchmarkResult, BenchmarkRun
from app.schemas.models import BenchmarkResultRead, BenchmarkRunCreate, BenchmarkRunRead
from app.schemas.pagination import Page
from app.services import benchmarking as svc
from app.services import models as model_svc
from app.workers import dispatch
from app.workers.queue import JOB_BENCHMARK

router = APIRouter(prefix="/benchmarks", tags=["benchmarks"])


@router.post("/runs", response_model=BenchmarkRunRead, status_code=201)
async def create_run(
    payload: BenchmarkRunCreate,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    model_ids = payload.config.get("model_ids") if payload.config else None
    if not model_ids:
        models = await model_svc.list_models(db, principal.tenant_id)
        model_ids = [str(model.id) for model in models[:4]]
    return await svc.create_run(
        db, principal.tenant_id, payload.name, payload.dataset, model_ids, payload.config
    )


@router.post("/runs/{run_id}/execute", response_model=BenchmarkRunRead)
async def execute_run(
    run_id: uuid.UUID,
    response: Response,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if settings.async_execution:
        run = await db.get(BenchmarkRun, run_id)
        if run is None or run.tenant_id != principal.tenant_id:
            raise HTTPException(404, "run not found")
        try:
            await dispatch.enqueue_run(JOB_BENCHMARK, principal.tenant_id, run_id)
        except RedisError as exc:
            raise HTTPException(503, "job queue unavailable") from exc
        run.status = "queued"
        await db.commit()
        await db.refresh(run)
        response.status_code = 202
        return run
    try:
        return await svc.run_benchmark(db, principal.tenant_id, run_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/runs", response_model=Page[BenchmarkRunRead])
async def list_runs(
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(BenchmarkRun)
        .where(BenchmarkRun.tenant_id == principal.tenant_id)
        .order_by(BenchmarkRun.created_at.desc())
    )
    items, total = await fetch_page(db, stmt, params)
    return Page(items=items, total=total, limit=params.limit, offset=params.offset)


@router.get("/runs/{run_id}/results", response_model=list[BenchmarkResultRead])
async def results(
    run_id: uuid.UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    run = await db.get(BenchmarkRun, run_id)
    if run is None or run.tenant_id != principal.tenant_id:
        raise HTTPException(404, "run not found")
    result = await db.execute(
        select(BenchmarkResult).where(
            BenchmarkResult.run_id == run_id,
            BenchmarkResult.tenant_id == principal.tenant_id,
        )
    )
    return list(result.scalars().all())
