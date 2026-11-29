from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.traces import TraceCreate, TraceRead, TraceDetail, TraceUpdate, SpanCreate, SpanRead
from app.services import tracing as svc
from app.services import failures as fail_svc

router = APIRouter(prefix="/traces", tags=["traces"])


@router.post("", response_model=TraceRead, status_code=201)
async def create_trace(payload: TraceCreate, db: AsyncSession = Depends(get_db)):
    return await svc.create_trace(db, payload)


@router.get("", response_model=dict)
async def list_traces(
    agent_name: str | None = None,
    status: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    items, total = await svc.list_traces(db, agent_name, status, limit, offset)
    return {"items": [TraceRead.model_validate(t) for t in items], "total": total}


@router.get("/{trace_id}", response_model=TraceDetail)
async def get_trace(trace_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    t = await svc.get_trace(db, trace_id)
    if not t:
        raise HTTPException(404, "trace not found")
    detail = TraceDetail.model_validate(t)
    detail.spans = [SpanRead.model_validate(s) for s in t.spans]
    return detail


@router.patch("/{trace_id}", response_model=TraceRead)
async def update_trace(trace_id: uuid.UUID, payload: TraceUpdate, db: AsyncSession = Depends(get_db)):
    t = await svc.update_trace(db, trace_id, payload)
    if not t:
        raise HTTPException(404, "trace not found")
    return t


@router.post("/{trace_id}/finalize", response_model=TraceRead)
async def finalize_trace(trace_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    t = await svc.finalize_trace(db, trace_id)
    if not t:
        raise HTTPException(404, "trace not found")
    return t


@router.post("/spans", response_model=SpanRead, status_code=201)
async def add_span(payload: SpanCreate, db: AsyncSession = Depends(get_db)):
    return await svc.add_span(db, payload)


@router.post("/{trace_id}/detect-failures")
async def detect_failures(trace_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    failures = await fail_svc.detect_for_trace(db, trace_id)
    return {"detected": len(failures)}
