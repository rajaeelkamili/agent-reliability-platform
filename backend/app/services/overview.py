"""Time-windowed health overview, compared with the previous window of equal length."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Integer, and_, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Failure
from app.models.trace import AgentTrace, Span
from app.schemas.analytics import (
    AgentHealth,
    Overview,
    OverviewBucket,
    OverviewModel,
    WindowStats,
)

# Window name -> (window length, bucket length), in hours.
WINDOWS = {"24h": (24, 1), "7d": (168, 12), "30d": (720, 24)}

_FAILED = AgentTrace.status == "failed"
_COMPLETED = AgentTrace.status == "completed"
_DURATION_MS = func.extract("epoch", AgentTrace.ended_at - AgentTrace.started_at) * 1000


def _percentile(quantile: float) -> Any:
    # percentile_cont ignores NULLs, so running traces do not count.
    return func.percentile_cont(quantile).within_group(_DURATION_MS.asc())


def _in_window(tenant_id: uuid.UUID, start: datetime, end: datetime) -> Any:
    return and_(
        AgentTrace.tenant_id == tenant_id,
        AgentTrace.started_at >= start,
        AgentTrace.started_at < end,
    )


def _rounded(value: Any) -> float | None:
    return round(float(value), 2) if value is not None else None


def _rate(completed: int, failed: int) -> float | None:
    finished = completed + failed
    return round(completed / finished, 4) if finished else None


async def _stats(
    db: AsyncSession, tenant_id: uuid.UUID, start: datetime, end: datetime
) -> WindowStats:
    row = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(_COMPLETED),
                func.count().filter(_FAILED),
                _percentile(0.5),
                _percentile(0.95),
                func.coalesce(func.sum(AgentTrace.total_cost_usd), 0.0),
                func.coalesce(func.sum(AgentTrace.total_tokens), 0),
            ).where(_in_window(tenant_id, start, end))
        )
    ).one()
    return WindowStats(
        traces=row[0],
        completed=row[1],
        failed=row[2],
        success_rate=_rate(row[1], row[2]),
        latency_p50_ms=_rounded(row[3]),
        latency_p95_ms=_rounded(row[4]),
        cost_usd=round(float(row[5]), 6),
        tokens=int(row[6]),
    )


async def _series(
    db: AsyncSession, tenant_id: uuid.UUID, start: datetime, end: datetime, bucket_hours: int
) -> list[OverviewBucket]:
    seconds = bucket_hours * 3600
    index = cast(
        func.floor(func.extract("epoch", AgentTrace.started_at - start) / seconds), Integer
    ).label("bucket")
    rows = await db.execute(
        select(
            index,
            func.count().filter(_COMPLETED),
            func.count().filter(_FAILED),
            _percentile(0.95),
            func.coalesce(func.sum(AgentTrace.total_cost_usd), 0.0),
        )
        .where(_in_window(tenant_id, start, end))
        .group_by(index)
    )
    found = {row[0]: row for row in rows.all()}
    series = []
    for position in range(int((end - start).total_seconds() // seconds)):
        row = found.get(position)
        series.append(
            OverviewBucket(
                start=start + timedelta(seconds=position * seconds),
                completed=row[1] if row else 0,
                failed=row[2] if row else 0,
                latency_p95_ms=_rounded(row[3]) if row else None,
                cost_usd=round(float(row[4]), 6) if row else 0.0,
            )
        )
    return series


async def _agents(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    previous_start: datetime,
    start: datetime,
    end: datetime,
) -> list[AgentHealth]:
    current = AgentTrace.started_at >= start
    rows = (
        await db.execute(
            select(
                AgentTrace.agent_name,
                func.count().filter(current),
                func.count().filter(current, _COMPLETED),
                func.count().filter(current, _FAILED),
                func.count().filter(~current, _COMPLETED),
                func.count().filter(~current, _FAILED),
                func.percentile_cont(0.95).within_group(_DURATION_MS.asc()).filter(current),
            )
            .where(_in_window(tenant_id, previous_start, end))
            .group_by(AgentTrace.agent_name)
        )
    ).all()
    latest_failures = {
        name: (trace_id, started_at)
        for name, trace_id, started_at in (
            await db.execute(
                select(AgentTrace.agent_name, AgentTrace.id, AgentTrace.started_at)
                .where(_in_window(tenant_id, start, end), _FAILED)
                .distinct(AgentTrace.agent_name)
                .order_by(AgentTrace.agent_name, AgentTrace.started_at.desc())
            )
        ).all()
    }
    agents = []
    for name, traces, completed, failed, was_completed, was_failed, p95 in rows:
        if not traces:
            continue
        trace_id, failed_at = latest_failures.get(name, (None, None))
        agents.append(
            AgentHealth(
                agent_name=name,
                traces=traces,
                failed=failed,
                success_rate=_rate(completed, failed),
                previous_success_rate=_rate(was_completed, was_failed),
                latency_p95_ms=_rounded(p95),
                last_failed_trace_id=trace_id,
                last_failed_at=failed_at,
            )
        )
    agents.sort(key=lambda agent: (-agent.failed, -agent.traces, agent.agent_name))
    return agents


async def overview(
    db: AsyncSession, tenant_id: uuid.UUID, window: str, now: datetime | None = None
) -> Overview:
    window_hours, bucket_hours = WINDOWS[window]
    end = now or datetime.now(UTC)
    start = end - timedelta(hours=window_hours)
    previous_start = start - timedelta(hours=window_hours)

    failures = await db.execute(
        select(Failure.type, func.count())
        .join(AgentTrace, AgentTrace.id == Failure.trace_id)
        .where(Failure.tenant_id == tenant_id, _in_window(tenant_id, start, end))
        .group_by(Failure.type)
        .order_by(func.count().desc(), Failure.type)
    )
    cost = func.coalesce(func.sum(Span.cost_usd), 0.0)
    models = await db.execute(
        select(Span.model, func.count(), cost)
        .join(AgentTrace, AgentTrace.id == Span.trace_id)
        .where(
            Span.tenant_id == tenant_id,
            Span.model.is_not(None),
            _in_window(tenant_id, start, end),
        )
        .group_by(Span.model)
        .order_by(cost.desc(), Span.model)
    )
    return Overview(
        window_hours=window_hours,
        bucket_hours=bucket_hours,
        start=start,
        end=end,
        current=await _stats(db, tenant_id, start, end),
        previous=await _stats(db, tenant_id, previous_start, start),
        series=await _series(db, tenant_id, start, end, bucket_hours),
        agents=await _agents(db, tenant_id, previous_start, start, end),
        failure_counts={kind: count for kind, count in failures.all()},
        models=[
            OverviewModel(model=model or "", calls=calls, cost_usd=round(float(spend), 6))
            for model, calls, spend in models.all()
        ],
    )
