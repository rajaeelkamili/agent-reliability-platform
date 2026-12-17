from __future__ import annotations

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.trace import AgentTrace, Span
from app.models.entities import Failure, LLMModel
from app.schemas.analytics import AnalyticsSummary


async def summary(db: AsyncSession) -> AnalyticsSummary:
    total_traces = (await db.execute(select(func.count()).select_from(AgentTrace))).scalar_one()
    success = (await db.execute(select(func.count()).select_from(AgentTrace).where(AgentTrace.status == "completed"))).scalar_one()
    success_rate = (success / total_traces) if total_traces else 0.0

    # avg latency across spans
    avg_lat = (await db.execute(select(func.avg(Span.latency_ms)).select_from(Span))).scalar_one() or 0.0
    total_cost = (await db.execute(select(func.coalesce(func.sum(AgentTrace.total_cost_usd), 0.0)))).scalar_one()
    total_tokens = (await db.execute(select(func.coalesce(func.sum(AgentTrace.total_tokens), 0)))).scalar_one()

    # failure counts by type
    res = await db.execute(select(Failure.type, func.count()).group_by(Failure.type))
    failure_counts = {t: c for t, c in res.all()}

    # model usage: count spans by model, cost (tool spans have no model)
    res = await db.execute(select(Span.model, func.count(), func.coalesce(func.sum(Span.cost_usd), 0.0)).where(Span.model.is_not(None)).group_by(Span.model))
    model_usage = [{"model": m, "calls": c, "cost_usd": float(cost)} for m, c, cost in res.all()]

    # latency histogram buckets
    buckets = [0, 100, 250, 500, 1000, 2500, 5000, 10000, 100000]
    hist = []
    for i in range(len(buckets) - 1):
        lo, hi = buckets[i], buckets[i + 1]
        cnt = (await db.execute(
            select(func.count()).select_from(Span).where(Span.latency_ms >= lo, Span.latency_ms < hi)
        )).scalar_one()
        hist.append({"bucket": f"{lo}-{hi}ms", "count": cnt})

    return AnalyticsSummary(
        total_traces=int(total_traces),
        success_rate=round(float(success_rate), 4),
        avg_latency_ms=round(float(avg_lat), 2),
        total_cost_usd=round(float(total_cost), 4),
        total_tokens=int(total_tokens),
        failure_counts=failure_counts,
        model_usage=model_usage,
        latency_histogram=hist,
    )
