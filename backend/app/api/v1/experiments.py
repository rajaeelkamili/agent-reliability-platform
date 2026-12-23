from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_admin, require_read
from app.core.pagination import PageParams, page_params
from app.db.session import get_db
from app.models.entities import ExperimentEvent
from app.schemas.experiments import (
    ExperimentCreate,
    ExperimentEvaluateRequest,
    ExperimentEventList,
    ExperimentEventRead,
    ExperimentRead,
    ExperimentTransitionRequest,
)
from app.schemas.pagination import Page
from app.services import experiments as svc

router = APIRouter(tags=["experiments"])


@router.post("/experiments", response_model=ExperimentRead, status_code=201)
async def create(
    payload: ExperimentCreate,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    experiment = await svc.create_experiment(
        db,
        principal.tenant_id,
        actor=str(principal.api_key_id or "admin"),
        payload=payload.model_dump(),
    )
    return experiment


@router.get("/experiments", response_model=Page[ExperimentRead])
async def list_experiments(
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    items, total = await svc.list_experiments_page(db, principal.tenant_id, params)
    return Page(items=items, total=total, limit=params.limit, offset=params.offset)


@router.get("/experiments/{experiment_id}", response_model=ExperimentRead)
async def get_experiment(
    experiment_id: uuid.UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    experiment = await svc.get_experiment(db, principal.tenant_id, experiment_id)
    if experiment is None:
        raise HTTPException(404, "experiment not found")
    return experiment


@router.get("/experiments/{experiment_id}/events", response_model=ExperimentEventList)
async def get_events(
    experiment_id: uuid.UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    experiment = await svc.get_experiment(db, principal.tenant_id, experiment_id)
    if experiment is None:
        raise HTTPException(404, "experiment not found")
    events = (
        (
            await db.execute(
                select(ExperimentEvent).where(
                    ExperimentEvent.tenant_id == principal.tenant_id,
                    ExperimentEvent.experiment_id == experiment_id,
                )
            )
        )
        .scalars()
        .all()
    )
    ordered = sorted(events, key=lambda e: e.created_at, reverse=True)
    items = [
        ExperimentEventRead(
            id=e.id,
            experiment_id=e.experiment_id,
            action=e.action,
            actor=e.actor,
            note=e.note,
            payload=e.payload or {},
            created_at=e.created_at,
        )
        for e in ordered[:100]
    ]
    return ExperimentEventList(items=items, total=len(items))


@router.post("/experiments/{experiment_id}/submit", response_model=ExperimentRead)
async def submit(
    experiment_id: uuid.UUID,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    experiment = await svc.get_experiment(db, principal.tenant_id, experiment_id)
    if experiment is None:
        raise HTTPException(404, "experiment not found")
    actor = str(principal.api_key_id or "admin")
    return await svc.submit(db, principal.tenant_id, experiment, actor)


@router.post("/experiments/{experiment_id}/approve", response_model=ExperimentRead)
async def approve(
    experiment_id: uuid.UUID,
    payload: ExperimentTransitionRequest | None = Body(default=None),
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    experiment = await svc.get_experiment(db, principal.tenant_id, experiment_id)
    if experiment is None:
        raise HTTPException(404, "experiment not found")
    note = payload.note if payload is not None else None
    return await svc.approve(
        db, principal.tenant_id, experiment, str(principal.api_key_id or "admin"), note
    )


@router.post("/experiments/{experiment_id}/reject", response_model=ExperimentRead)
async def reject(
    experiment_id: uuid.UUID,
    payload: ExperimentTransitionRequest | None = Body(default=None),
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    experiment = await svc.get_experiment(db, principal.tenant_id, experiment_id)
    if experiment is None:
        raise HTTPException(404, "experiment not found")
    note = payload.note if payload is not None else None
    return await svc.reject(
        db, principal.tenant_id, experiment, str(principal.api_key_id or "admin"), note
    )


@router.post("/experiments/{experiment_id}/start", response_model=ExperimentRead)
async def start(
    experiment_id: uuid.UUID,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    experiment = await svc.get_experiment(db, principal.tenant_id, experiment_id)
    if experiment is None:
        raise HTTPException(404, "experiment not found")
    actor = str(principal.api_key_id or "admin")
    return await svc.start(db, principal.tenant_id, experiment, actor)


@router.post("/experiments/{experiment_id}/evaluate", response_model=ExperimentRead)
async def evaluate(
    experiment_id: uuid.UUID,
    payload: ExperimentEvaluateRequest | None = Body(default=None),
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    experiment = await svc.get_experiment(db, principal.tenant_id, experiment_id)
    if experiment is None:
        raise HTTPException(404, "experiment not found")
    return await svc.evaluate(db, principal.tenant_id, experiment)


@router.post("/experiments/{experiment_id}/rollback", response_model=ExperimentRead)
async def rollback(
    experiment_id: uuid.UUID,
    payload: ExperimentTransitionRequest | None = Body(default=None),
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    experiment = await svc.get_experiment(db, principal.tenant_id, experiment_id)
    if experiment is None:
        raise HTTPException(404, "experiment not found")
    note = payload.note if payload is not None else None
    return await svc.rollback(
        db, principal.tenant_id, experiment, str(principal.api_key_id or "admin"), note
    )


@router.get("/experiments/{experiment_id}/assignment")
async def get_assignment(
    experiment_id: uuid.UUID,
    subject_id: str,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    experiment = await svc.get_experiment(db, principal.tenant_id, experiment_id)
    if experiment is None:
        raise HTTPException(404, "experiment not found")
    return await svc.assign(db, principal.tenant_id, experiment, subject_id)
