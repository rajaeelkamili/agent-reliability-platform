from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_admin, require_read
from app.db.session import get_db
from app.models.entities import EvalDataset, EvalItem, EvalRun, Evaluator, EvaluatorVersion
from app.schemas.evaluations import (
    EvalDatasetCreate,
    EvalDatasetRead,
    EvalItemCreate,
    EvalResultRead,
    EvalRunCreate,
    EvalRunRead,
    EvaluatorCreate,
    EvaluatorRead,
    EvaluatorVersionCreate,
    EvaluatorVersionRead,
)
from app.services import evaluation as svc
from app.services import evaluators as evaluator_svc

router = APIRouter(prefix="/evaluations", tags=["evaluations"])


@router.post("/datasets", response_model=EvalDatasetRead, status_code=201)
async def create_dataset(
    payload: EvalDatasetCreate,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    dataset = EvalDataset(tenant_id=principal.tenant_id, **payload.model_dump())
    db.add(dataset)
    await db.commit()
    await db.refresh(dataset)
    return dataset


@router.get("/datasets", response_model=list[EvalDatasetRead])
async def list_datasets(
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EvalDataset)
        .where(EvalDataset.tenant_id == principal.tenant_id)
        .order_by(EvalDataset.created_at.desc())
    )
    return list(result.scalars().all())


@router.post("/datasets/{dataset_id}/items", status_code=201)
async def add_item(
    dataset_id: uuid.UUID,
    payload: EvalItemCreate,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    dataset = await db.get(EvalDataset, dataset_id)
    if dataset is None or dataset.tenant_id != principal.tenant_id:
        raise HTTPException(404, "dataset not found")
    item = EvalItem(
        tenant_id=principal.tenant_id,
        dataset_id=dataset_id,
        input=payload.input,
        expected=payload.expected,
        metadata_=payload.metadata,
    )
    db.add(item)
    await db.flush()
    await svc.refresh_dataset_hash(db, principal.tenant_id, dataset)
    await db.commit()
    await db.refresh(item)
    return {"id": str(item.id), "dataset_version": dataset.version}


@router.post("/evaluators", response_model=EvaluatorRead, status_code=201)
async def create_evaluator(
    payload: EvaluatorCreate,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    evaluator = Evaluator(tenant_id=principal.tenant_id, **payload.model_dump())
    db.add(evaluator)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "an evaluator with that name already exists") from exc
    await db.refresh(evaluator)
    return evaluator


@router.get("/evaluators", response_model=list[EvaluatorRead])
async def list_evaluators(
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Evaluator)
        .where(Evaluator.tenant_id == principal.tenant_id)
        .order_by(Evaluator.name)
    )
    return list(result.scalars().all())


@router.post(
    "/evaluators/{evaluator_id}/versions",
    response_model=EvaluatorVersionRead,
    status_code=201,
)
async def create_evaluator_version(
    evaluator_id: uuid.UUID,
    payload: EvaluatorVersionCreate,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    evaluator = await db.get(Evaluator, evaluator_id)
    if evaluator is None or evaluator.tenant_id != principal.tenant_id:
        raise HTTPException(404, "evaluator not found")
    version = EvaluatorVersion(
        tenant_id=principal.tenant_id,
        evaluator_id=evaluator_id,
        version=payload.version,
        config=payload.config,
        code_hash=payload.code_hash
        or evaluator_svc.code_hash(evaluator.name, payload.version, payload.config),
        calibration=payload.calibration,
    )
    db.add(version)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "that evaluator version already exists") from exc
    await db.refresh(version)
    return version


@router.get(
    "/evaluators/{evaluator_id}/versions", response_model=list[EvaluatorVersionRead]
)
async def list_evaluator_versions(
    evaluator_id: uuid.UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    evaluator = await db.get(Evaluator, evaluator_id)
    if evaluator is None or evaluator.tenant_id != principal.tenant_id:
        raise HTTPException(404, "evaluator not found")
    result = await db.execute(
        select(EvaluatorVersion)
        .where(
            EvaluatorVersion.evaluator_id == evaluator_id,
            EvaluatorVersion.tenant_id == principal.tenant_id,
        )
        .order_by(EvaluatorVersion.version)
    )
    return list(result.scalars().all())


@router.post("/runs", response_model=EvalRunRead, status_code=201)
async def create_run(
    payload: EvalRunCreate,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await svc.create_run(
            db,
            principal.tenant_id,
            payload.dataset_id,
            payload.model_id,
            evaluator_name=payload.evaluator,
            evaluator_version=payload.evaluator_version,
            seed=payload.seed,
            temperature=payload.temperature,
            config=payload.config,
        )
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/runs/{run_id}/execute", response_model=EvalRunRead)
async def execute_run(
    run_id: uuid.UUID,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await svc.run_eval(db, principal.tenant_id, run_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/runs", response_model=list[EvalRunRead])
async def list_runs(
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EvalRun)
        .where(EvalRun.tenant_id == principal.tenant_id)
        .order_by(EvalRun.created_at.desc())
    )
    return list(result.scalars().all())


@router.get("/runs/{run_id}", response_model=EvalRunRead)
async def get_run(
    run_id: uuid.UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    run = await db.get(EvalRun, run_id)
    if run is None or run.tenant_id != principal.tenant_id:
        raise HTTPException(404, "run not found")
    return run


@router.get("/runs/{run_id}/results", response_model=list[EvalResultRead])
async def list_run_results(
    run_id: uuid.UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    run = await db.get(EvalRun, run_id)
    if run is None or run.tenant_id != principal.tenant_id:
        raise HTTPException(404, "run not found")
    return await svc.list_results(db, principal.tenant_id, run_id)
