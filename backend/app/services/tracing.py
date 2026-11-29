from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.trace import AgentTrace, Span
from app.schemas.traces import TraceCreate, TraceUpdate, SpanCreate


async def create_trace(db: AsyncSession, payload: TraceCreate) -> AgentTrace:
    trace = AgentTrace(
        id=payload.id or uuid.uuid4(),
        agent_name=payload.agent_name,
        status=payload.status,
        started_at=payload.started_at or datetime.now(timezone.utc),
        ended_at=payload.ended_at,
        total_tokens=payload.total_tokens,
        total_cost_usd=payload.total_cost_usd,
        metadata_=payload.metadata,
    )
    db.add(trace)
    await db.commit()
    await db.refresh(trace)
    return trace


async def get_trace(db: AsyncSession, trace_id: uuid.UUID) -> AgentTrace | None:
    stmt = select(AgentTrace).where(AgentTrace.id == trace_id).options(selectinload(AgentTrace.spans))
    res = await db.execute(stmt)
    return res.scalar_one_or_none()


async def list_traces(
    db: AsyncSession,
    agent_name: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AgentTrace], int]:
    stmt = select(AgentTrace)
    count_stmt = select(func.count()).select_from(AgentTrace)
    if agent_name:
        stmt = stmt.where(AgentTrace.agent_name == agent_name)
        count_stmt = count_stmt.where(AgentTrace.agent_name == agent_name)
    if status:
        stmt = stmt.where(AgentTrace.status == status)
        count_stmt = count_stmt.where(AgentTrace.status == status)
    stmt = stmt.order_by(AgentTrace.started_at.desc()).limit(limit).offset(offset)
    res = await db.execute(stmt)
    items = list(res.scalars().all())
    total = (await db.execute(count_stmt)).scalar_one()
    return items, total


async def update_trace(db: AsyncSession, trace_id: uuid.UUID, payload: TraceUpdate) -> AgentTrace | None:
    trace = await get_trace(db, trace_id)
    if not trace:
        return None
    if payload.status is not None:
        trace.status = payload.status
    if payload.ended_at is not None:
        trace.ended_at = payload.ended_at
    if payload.total_tokens is not None:
        trace.total_tokens = payload.total_tokens
    if payload.total_cost_usd is not None:
        trace.total_cost_usd = payload.total_cost_usd
    if payload.metadata is not None:
        trace.metadata_ = payload.metadata
    await db.commit()
    await db.refresh(trace)
    return trace


async def add_span(db: AsyncSession, payload: SpanCreate) -> Span:
    span = Span(
        id=payload.id or uuid.uuid4(),
        trace_id=payload.trace_id,
        parent_span_id=payload.parent_span_id,
        name=payload.name,
        kind=payload.kind,
        status=payload.status,
        started_at=payload.started_at or datetime.now(timezone.utc),
        ended_at=payload.ended_at,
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


async def finalize_trace(db: AsyncSession, trace_id: uuid.UUID) -> AgentTrace | None:
    trace = await get_trace(db, trace_id)
    if not trace:
        return None
    trace.ended_at = trace.ended_at or datetime.now(timezone.utc)
    trace.status = "completed" if trace.status == "running" else trace.status
    # aggregate
    spans = trace.spans
    trace.total_tokens = sum((s.tokens_input + s.tokens_output) for s in spans)
    trace.total_cost_usd = sum(s.cost_usd for s in spans)
    await db.commit()
    await db.refresh(trace)
    return trace
