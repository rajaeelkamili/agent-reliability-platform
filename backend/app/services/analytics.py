from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Failure
from app.models.trace import AgentTrace, Span
from app.schemas.analytics import AnalyticsSummary


async def summary(db: AsyncSession, tenant_id: uuid.UUID) -> AnalyticsSummary:
    total_traces = (
        await db.execute(
            select(func.count())
            .select_from(AgentTrace)
            .where(AgentTrace.tenant_id == tenant_id)
        )
    ).scalar_one()
    completed = (
        await db.execute(
            select(func.count())
            .select_from(AgentTrace)
            .where(AgentTrace.tenant_id == tenant_id, AgentTrace.status == "completed")
        )
    ).scalar_one()
    failed = (
        await db.execute(
            select(func.count())
            .select_from(AgentTrace)
            .where(AgentTrace.tenant_id == tenant_id, AgentTrace.status == "failed")
        )
    ).scalar_one()
    finished = completed + failed
    success_rate = (completed / finished) if finished else 0.0

    avg_latency = (
        await db.execute(
            select(func.avg(Span.latency_ms)).where(Span.tenant_id == tenant_id)
        )
    ).scalar_one() or 0.0
    total_cost = (
        await db.execute(
            select(func.coalesce(func.sum(AgentTrace.total_cost_usd), 0.0)).where(
                AgentTrace.tenant_id == tenant_id
            )
        )
    ).scalar_one()
    total_tokens = (
        await db.execute(
            select(func.coalesce(func.sum(AgentTrace.total_tokens), 0)).where(
                AgentTrace.tenant_id == tenant_id
            )
        )
    ).scalar_one()

    failure_rows = await db.execute(
        select(Failure.type, func.count())
        .where(Failure.tenant_id == tenant_id)
        .group_by(Failure.type)
    )
    failure_counts = {failure_type: count for failure_type, count in failure_rows.all()}

    usage_rows = await db.execute(
        select(Span.model, func.count(), func.coalesce(func.sum(Span.cost_usd), 0.0))
        .where(Span.tenant_id == tenant_id, Span.model.is_not(None))
        .group_by(Span.model)
    )
    model_usage = [
        {"model": model, "calls": calls, "cost_usd": float(cost)}
        for model, calls, cost in usage_rows.all()
    ]

    buckets = [0, 100, 250, 500, 1000, 2500, 5000, 10000, 100000]
    histogram = []
    for low, high in zip(buckets, buckets[1:], strict=False):
        count = (
            await db.execute(
                select(func.count())
                .select_from(Span)
                .where(
                    Span.tenant_id == tenant_id,
                    Span.latency_ms >= low,
                    Span.latency_ms < high,
                )
            )
        ).scalar_one()
        histogram.append({"bucket": f"{low}-{high}ms", "count": count})

    return AnalyticsSummary(
        total_traces=int(total_traces),
        completed_traces=int(completed),
        failed_traces=int(failed),
        running_traces=int(total_traces - completed - failed),
        success_rate=round(float(success_rate), 4),
        error_rate=round(float(1 - success_rate), 4) if finished else 0.0,
        avg_latency_ms=round(float(avg_latency), 2),
        total_cost_usd=round(float(total_cost), 4),
        total_tokens=int(total_tokens),
        failure_counts=failure_counts,
        model_usage=model_usage,
        latency_histogram=histogram,
    )
