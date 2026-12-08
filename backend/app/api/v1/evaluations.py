from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import Principal, require_admin, require_read
from app.core.pagination import PageParams, fetch_page, page_params
from app.db.session import get_db
from app.models.entities import (
    DatasetVersion,
    EvalDataset,
    EvalItem,
    EvalResult,
    EvalRun,
    Evaluator,
    EvaluatorVersion,
)
from app.schemas.evaluations import (
    DatasetVersionRead,
    EvalDatasetCreate,
    EvalDatasetRead,
    EvalItemCreate,
    EvalResultRead,
    EvalRunCreate,
    EvalRunRead,
    EvaluatorCalibrationRead,
    EvaluatorCalibrationRequest,
    EvaluatorCreate,
    EvaluatorRead,
    EvaluatorVersionCreate,
    EvaluatorVersionRead,
)
from app.schemas.pagination import Page
from app.services import evaluation as svc
from app.services import evaluators as evaluator_svc
from app.services.audit import actor_from, record
from app.services.models import get_model
from app.workers import dispatch
from app.workers.queue import JOB_EVALUATE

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


@router.get("/datasets", response_model=Page[EvalDatasetRead])
async def list_datasets(
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(EvalDataset)
        .where(EvalDataset.tenant_id == principal.tenant_id)
        .order_by(EvalDataset.created_at.desc())
    )
    items, total = await fetch_page(db, stmt, params)
    return Page(items=items, total=total, limit=params.limit, offset=params.offset)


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


@router.post(
    "/datasets/{dataset_id}/versions",
    response_model=DatasetVersionRead,
    status_code=201,
)
async def create_dataset_version(
    dataset_id: uuid.UUID,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Snapshot the dataset's current content as an immutable version.

    Repeating this for unchanged content returns the existing version.
    """
    dataset = await db.get(EvalDataset, dataset_id)
    if dataset is None or dataset.tenant_id != principal.tenant_id:
        raise HTTPException(404, "dataset not found")
    actor = actor_from(principal)
    version = await svc.snapshot_dataset(
        db, principal.tenant_id, dataset, created_by=actor.label
    )
    await record(
        db,
        tenant_id=principal.tenant_id,
        actor=actor,
        action="dataset.snapshot_requested",
        resource_type="dataset_version",
        resource_id=version.id,
        metadata={
            "dataset_id": str(dataset.id),
            "version": version.version,
            "item_count": version.item_count,
            "content_hash": version.content_hash,
        },
    )
    await db.commit()
    await db.refresh(version)
    return version


@router.get(
    "/datasets/{dataset_id}/versions",
    response_model=Page[DatasetVersionRead],
)
async def list_dataset_versions(
    dataset_id: uuid.UUID,
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    dataset = await db.get(EvalDataset, dataset_id)
    if dataset is None or dataset.tenant_id != principal.tenant_id:
        raise HTTPException(404, "dataset not found")
    stmt = (
        select(DatasetVersion)
        .where(
            DatasetVersion.dataset_id == dataset_id,
            DatasetVersion.tenant_id == principal.tenant_id,
        )
        .order_by(DatasetVersion.version.desc())
    )
    items, total = await fetch_page(db, stmt, params)
    return Page(items=items, total=total, limit=params.limit, offset=params.offset)


@router.get(
    "/datasets/{dataset_id}/versions/{version_id}",
    response_model=DatasetVersionRead,
)
async def get_dataset_version(
    dataset_id: uuid.UUID,
    version_id: uuid.UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    version = await svc.get_dataset_version(
        db, principal.tenant_id, dataset_id, version_id
    )
    if version is None:
        raise HTTPException(404, "dataset version not found")
    return version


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


@router.get("/evaluators", response_model=Page[EvaluatorRead])
async def list_evaluators(
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Evaluator)
        .where(Evaluator.tenant_id == principal.tenant_id)
        .order_by(Evaluator.name)
    )
    items, total = await fetch_page(db, stmt, params)
    return Page(items=items, total=total, limit=params.limit, offset=params.offset)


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
        calibration={},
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


@router.post(
    "/evaluators/{evaluator_id}/versions/{version_id}/calibrate",
    response_model=EvaluatorCalibrationRead,
)
async def calibrate_evaluator_version(
    evaluator_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: EvaluatorCalibrationRequest,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    evaluator = await db.get(Evaluator, evaluator_id)
    if evaluator is None or evaluator.tenant_id != principal.tenant_id:
        raise HTTPException(404, "evaluator not found")
    version = await db.get(EvaluatorVersion, version_id)
    if (
        version is None
        or version.tenant_id != principal.tenant_id
        or version.evaluator_id != evaluator_id
    ):
        raise HTTPException(404, "evaluator version not found")
    if evaluator.kind != "judge":
        raise HTTPException(400, "calibration is only supported for judge evaluators")

    dataset = await db.get(EvalDataset, payload.dataset_id)
    if dataset is None or dataset.tenant_id != principal.tenant_id:
        raise HTTPException(404, "dataset not found")
    if payload.model_id is not None and await get_model(
        db, principal.tenant_id, payload.model_id
    ) is None:
        raise HTTPException(404, "model not found")
    try:
        return await svc.calibrate_version(
            db,
            principal.tenant_id,
            evaluator,
            version,
            dataset,
            model_id=payload.model_id,
            min_samples=payload.min_samples,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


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
            dataset_version_id=payload.dataset_version_id,
        )
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/runs/{run_id}/execute", response_model=EvalRunRead)
async def execute_run(
    run_id: uuid.UUID,
    response: Response,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if settings.async_execution:
        run = await db.get(EvalRun, run_id)
        if run is None or run.tenant_id != principal.tenant_id:
            raise HTTPException(404, "run not found")
        try:
            await dispatch.enqueue_run(JOB_EVALUATE, principal.tenant_id, run_id)
        except RedisError as exc:
            raise HTTPException(503, "job queue unavailable") from exc
        run.status = "queued"
        await db.commit()
        await db.refresh(run)
        response.status_code = 202
        return run
    try:
        return await svc.run_eval(db, principal.tenant_id, run_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/runs", response_model=Page[EvalRunRead])
async def list_runs(
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(EvalRun)
        .where(EvalRun.tenant_id == principal.tenant_id)
        .order_by(EvalRun.created_at.desc())
    )
    items, total = await fetch_page(db, stmt, params)
    return Page(items=items, total=total, limit=params.limit, offset=params.offset)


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


@router.get("/runs/{run_id}/results", response_model=Page[EvalResultRead])
async def list_run_results(
    run_id: uuid.UUID,
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    run = await db.get(EvalRun, run_id)
    if run is None or run.tenant_id != principal.tenant_id:
        raise HTTPException(404, "run not found")
    stmt = (
        select(EvalResult)
        .where(EvalResult.run_id == run_id, EvalResult.tenant_id == principal.tenant_id)
        .order_by(EvalResult.created_at)
    )
    items, total = await fetch_page(db, stmt, params)
    return Page(items=items, total=total, limit=params.limit, offset=params.offset)
