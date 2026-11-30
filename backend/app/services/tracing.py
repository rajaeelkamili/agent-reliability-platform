from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.time import ensure_utc
from app.models.trace import AgentTrace, Span
from app.schemas.traces import SpanCreate, TraceCreate, TraceUpdate


async def create_trace(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID | None,
    payload: TraceCreate,
) -> AgentTrace:
    trace = AgentTrace(
        id=payload.id or uuid.uuid4(),
        tenant_id=tenant_id,
        project_id=project_id,
        otel_trace_id=payload.otel_trace_id,
        agent_name=payload.agent_name,
        status=payload.status,
        started_at=ensure_utc(payload.started_at) or datetime.now(UTC),
        ended_at=ensure_utc(payload.ended_at),
        is_complete=payload.status in {"completed", "failed"} and payload.ended_at is not None,
        total_tokens=payload.total_tokens,
        total_cost_usd=payload.total_cost_usd,
        metadata_=payload.metadata,
    )
    db.add(trace)
    await db.commit()
    await db.refresh(trace)
    return trace


async def get_trace(
    db: AsyncSession, tenant_id: uuid.UUID, trace_id: uuid.UUID
) -> AgentTrace | None:
    stmt = (
        select(AgentTrace)
        .where(AgentTrace.id == trace_id, AgentTrace.tenant_id == tenant_id)
        .options(selectinload(AgentTrace.spans))
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def list_traces(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    agent_name: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AgentTrace], int]:
    stmt = select(AgentTrace).where(AgentTrace.tenant_id == tenant_id)
    count_stmt = (
        select(func.count()).select_from(AgentTrace).where(AgentTrace.tenant_id == tenant_id)
    )
    if agent_name:
        stmt = stmt.where(AgentTrace.agent_name == agent_name)
        count_stmt = count_stmt.where(AgentTrace.agent_name == agent_name)
    if status:
        stmt = stmt.where(AgentTrace.status == status)
        count_stmt = count_stmt.where(AgentTrace.status == status)
    stmt = stmt.order_by(AgentTrace.started_at.desc()).limit(limit).offset(offset)
    items = list((await db.execute(stmt)).scalars().all())
    total = (await db.execute(count_stmt)).scalar_one()
    return items, total


async def update_trace(
    db: AsyncSession, tenant_id: uuid.UUID, trace_id: uuid.UUID, payload: TraceUpdate
) -> AgentTrace | None:
    trace = await get_trace(db, tenant_id, trace_id)
    if not trace:
        return None
    if payload.status is not None:
        trace.status = payload.status
    if payload.ended_at is not None:
        trace.ended_at = ensure_utc(payload.ended_at)
    if trace.status in {"completed", "failed", "cancelled"} and trace.ended_at is not None:
        trace.is_complete = True
    if payload.total_tokens is not None:
        trace.total_tokens = payload.total_tokens
    if payload.total_cost_usd is not None:
        trace.total_cost_usd = payload.total_cost_usd
    if payload.metadata is not None:
        trace.metadata_ = payload.metadata
    await db.commit()
    await db.refresh(trace)
    return trace


async def add_span(
    db: AsyncSession, tenant_id: uuid.UUID, payload: SpanCreate
) -> Span | None:
    trace = await db.get(AgentTrace, payload.trace_id)
    if trace is None or trace.tenant_id != tenant_id:
        return None
    span = Span(
        id=payload.id or uuid.uuid4(),
        tenant_id=tenant_id,
        trace_id=payload.trace_id,
        otel_span_id=payload.otel_span_id,
        parent_span_id=payload.parent_span_id,
        name=payload.name,
        kind=payload.kind,
        status=payload.status,
        started_at=ensure_utc(payload.started_at) or datetime.now(UTC),
        ended_at=ensure_utc(payload.ended_at),
        latency_ms=payload.latency_ms,
        input=payload.input,
        output=payload.output,
        attributes=payload.attributes,
        error=payload.error,
        tokens_input=payload.tokens_input,
        tokens_output=payload.tokens_output,
        cost_usd=payload.cost_usd,
        model=payload.model,
    )
    if span.latency_ms is None and span.started_at and span.ended_at:
        span.latency_ms = (span.ended_at - span.started_at).total_seconds() * 1000
    db.add(span)
    await db.commit()
    await db.refresh(span)
    return span


async def finalize_trace(
    db: AsyncSession, tenant_id: uuid.UUID, trace_id: uuid.UUID
) -> AgentTrace | None:
    trace = await get_trace(db, tenant_id, trace_id)
    if not trace:
        return None
    trace.ended_at = trace.ended_at or datetime.now(UTC)
    trace.status = "completed" if trace.status == "running" else trace.status
    trace.is_complete = True
    trace.total_tokens = sum((s.tokens_input + s.tokens_output) for s in trace.spans)
    trace.total_cost_usd = sum(s.cost_usd for s in trace.spans)
    await db.commit()
    await db.refresh(trace)
    return trace
