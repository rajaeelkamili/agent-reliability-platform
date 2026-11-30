from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_admin, require_ingest, require_read
from app.db.session import get_db
from app.schemas.timeline import TraceTimeline
from app.schemas.traces import (
    SpanCreate,
    SpanRead,
    TraceCreate,
    TraceDetail,
    TraceRead,
    TraceUpdate,
)
from app.services import failures as failure_svc
from app.services import timeline as timeline_svc
from app.services import tracing as svc

router = APIRouter(prefix="/traces", tags=["traces"])


@router.post("", response_model=TraceRead, status_code=201)
async def create_trace(
    payload: TraceCreate,
    principal: Principal = Depends(require_ingest),
    db: AsyncSession = Depends(get_db),
):
    return await svc.create_trace(db, principal.tenant_id, principal.project_id, payload)


@router.get("", response_model=dict)
async def list_traces(
    agent_name: str | None = None,
    status: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    items, total = await svc.list_traces(
        db, principal.tenant_id, agent_name, status, limit, offset
    )
    return {
        "items": [TraceRead.model_validate(item) for item in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/{trace_id}", response_model=TraceDetail)
async def get_trace(
    trace_id: uuid.UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    trace = await svc.get_trace(db, principal.tenant_id, trace_id)
    if not trace:
        raise HTTPException(404, "trace not found")
    detail = TraceDetail.model_validate(trace)
    detail.spans = [SpanRead.model_validate(span) for span in trace.spans]
    return detail


@router.get("/{trace_id}/timeline", response_model=TraceTimeline)
async def get_trace_timeline(
    trace_id: uuid.UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    trace = await svc.get_trace(db, principal.tenant_id, trace_id)
    if not trace:
        raise HTTPException(404, "trace not found")
    return timeline_svc.build_timeline(trace)


@router.patch("/{trace_id}", response_model=TraceRead)
async def update_trace(
    trace_id: uuid.UUID,
    payload: TraceUpdate,
    principal: Principal = Depends(require_ingest),
    db: AsyncSession = Depends(get_db),
):
    trace = await svc.update_trace(db, principal.tenant_id, trace_id, payload)
    if not trace:
        raise HTTPException(404, "trace not found")
    return trace


@router.post("/{trace_id}/finalize", response_model=TraceRead)
async def finalize_trace(
    trace_id: uuid.UUID,
    principal: Principal = Depends(require_ingest),
    db: AsyncSession = Depends(get_db),
):
    trace = await svc.finalize_trace(db, principal.tenant_id, trace_id)
    if not trace:
        raise HTTPException(404, "trace not found")
    return trace


@router.post("/spans", response_model=SpanRead, status_code=201)
async def add_span(
    payload: SpanCreate,
    principal: Principal = Depends(require_ingest),
    db: AsyncSession = Depends(get_db),
):
    span = await svc.add_span(db, principal.tenant_id, payload)
    if span is None:
        raise HTTPException(404, "trace not found")
    return span


@router.post("/{trace_id}/detect-failures")
async def detect_failures(
    trace_id: uuid.UUID,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    failures = await failure_svc.detect_for_trace(db, principal.tenant_id, trace_id)
    return {"detected": len(failures)}
