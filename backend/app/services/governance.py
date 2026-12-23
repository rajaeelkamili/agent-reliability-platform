from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageParams, fetch_page
from app.models.entities import SLO, Budget
from app.models.trace import AgentTrace, Span


def _percentile(values: list[float], quantile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(quantile * len(ordered)) - 1))
    return ordered[index]


def period_start(period: str, now: datetime) -> datetime:
    if period == "daily":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "weekly":
        return now - timedelta(days=7)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def create_slo(db: AsyncSession, tenant_id: uuid.UUID, payload: dict[str, Any]) -> SLO:
    slo = SLO(tenant_id=tenant_id, **payload)
    db.add(slo)
    await db.commit()
    await db.refresh(slo)
    return slo


async def list_slos(db: AsyncSession, tenant_id: uuid.UUID) -> list[SLO]:
    return list(
        (
            await db.execute(
                select(SLO).where(SLO.tenant_id == tenant_id).order_by(SLO.created_at.desc())
            )
        )
        .scalars()
        .all()
    )


async def list_slos_page(
    db: AsyncSession, tenant_id: uuid.UUID, params: PageParams
) -> tuple[list[SLO], int]:
    stmt = select(SLO).where(SLO.tenant_id == tenant_id).order_by(SLO.created_at.desc())
    return await fetch_page(db, stmt, params)


async def slo_status(
    db: AsyncSession, tenant_id: uuid.UUID, slo: SLO, now: datetime | None = None
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    window_start = now - timedelta(days=slo.window_days)

    filters = [AgentTrace.tenant_id == tenant_id, AgentTrace.started_at >= window_start]
    if slo.agent_name:
        filters.append(AgentTrace.agent_name == slo.agent_name)

    counts = dict(
        (
            await db.execute(
                select(AgentTrace.status, func.count())
                .where(*filters)
                .group_by(AgentTrace.status)
            )
        ).all()
    )
    total = sum(counts.values())
    completed = int(counts.get("completed", 0))
    failed = int(counts.get("failed", 0))
    finished = completed + failed
    success_rate = completed / finished if finished else None
    error_rate = failed / finished if finished else None

    latency_values = list(
        (
            await db.execute(
                select(Span.latency_ms)
                .join(AgentTrace, AgentTrace.id == Span.trace_id)
                .where(*filters, Span.latency_ms.is_not(None))
            )
        )
        .scalars()
        .all()
    )
    latency_p95 = _percentile([float(value) for value in latency_values if value is not None], 0.95)

    breaches: list[str] = []
    if success_rate is None:
        status = "no_data"
    else:
        if success_rate < slo.objective:
            breaches.append(
                f"success rate {success_rate:.4f} below objective {slo.objective:.4f}"
            )
        if slo.latency_target_ms is not None and latency_p95 > slo.latency_target_ms:
            breaches.append(
                f"p95 latency {latency_p95:.0f}ms above target {slo.latency_target_ms:.0f}ms"
            )
        if slo.error_rate_target is not None and error_rate is not None:
            if error_rate > slo.error_rate_target:
                breaches.append(
                    f"error rate {error_rate:.4f} above target {slo.error_rate_target:.4f}"
                )
        status = "breaching" if breaches else "meeting"

    budget = max(0.0, 1.0 - slo.objective)
    if error_rate is None:
        burn_rate = None
    elif budget <= 0:
        burn_rate = 0.0 if error_rate == 0 else 999.0
    else:
        burn_rate = round(min(error_rate / budget, 999.0), 4)

    return {
        "slo_id": str(slo.id),
        "name": slo.name,
        "agent_name": slo.agent_name,
        "objective": slo.objective,
        "window_days": slo.window_days,
        "window_start": window_start.isoformat(),
        "status": status,
        "meets_objective": status == "meeting",
        "success_rate": None if success_rate is None else round(success_rate, 6),
        "error_rate": None if error_rate is None else round(error_rate, 6),
        "latency_p95_ms": round(latency_p95, 2),
        "burn_rate": burn_rate,
        "breaches": breaches,
        "evidence": {
            "total_traces": total,
            "completed": completed,
            "failed": failed,
            "finished": finished,
            "latency_samples": len(latency_values),
            "latency_target_ms": slo.latency_target_ms,
            "error_rate_target": slo.error_rate_target,
        },
    }


async def create_budget(
    db: AsyncSession, tenant_id: uuid.UUID, payload: dict[str, Any]
) -> Budget:
    budget = Budget(tenant_id=tenant_id, **payload)
    db.add(budget)
    await db.commit()
    await db.refresh(budget)
    return budget


async def list_budgets(db: AsyncSession, tenant_id: uuid.UUID) -> list[Budget]:
    return list(
        (
            await db.execute(
                select(Budget)
                .where(Budget.tenant_id == tenant_id)
                .order_by(Budget.created_at.desc())
            )
        )
        .scalars()
        .all()
    )


async def list_budgets_page(
    db: AsyncSession, tenant_id: uuid.UUID, params: PageParams
) -> tuple[list[Budget], int]:
    stmt = (
        select(Budget).where(Budget.tenant_id == tenant_id).order_by(Budget.created_at.desc())
    )
    return await fetch_page(db, stmt, params)


async def budget_status(
    db: AsyncSession, tenant_id: uuid.UUID, budget: Budget, now: datetime | None = None
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    start = period_start(budget.period, now)
    filters = [AgentTrace.tenant_id == tenant_id, AgentTrace.started_at >= start]
    if budget.agent_name:
        filters.append(AgentTrace.agent_name == budget.agent_name)
    if budget.project_id:
        filters.append(AgentTrace.project_id == budget.project_id)

    spend = float(
        (
            await db.execute(
                select(func.coalesce(func.sum(AgentTrace.total_cost_usd), 0.0)).where(
                    *filters
                )
            )
        ).scalar_one()
        or 0.0
    )
    utilization = spend / budget.limit_usd if budget.limit_usd > 0 else 0.0
    if utilization >= 1.0:
        status = "exceeded"
    elif utilization >= budget.alert_threshold:
        status = "warning"
    else:
        status = "ok"
    return {
        "budget_id": str(budget.id),
        "name": budget.name,
        "agent_name": budget.agent_name,
        "period": budget.period,
        "period_start": start.isoformat(),
        "limit_usd": budget.limit_usd,
        "spend_usd": round(spend, 6),
        "remaining_usd": round(max(0.0, budget.limit_usd - spend), 6),
        "utilization": round(utilization, 4),
        "alert_threshold": budget.alert_threshold,
        "hard_stop": budget.hard_stop,
        "status": status,
    }


async def hard_stop_breach(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID | None,
    agent_name: str | None,
) -> dict[str, Any] | None:
    budgets = await list_budgets(db, tenant_id)
    for budget in budgets:
        if not budget.hard_stop:
            continue
        if budget.agent_name and budget.agent_name != agent_name:
            continue
        if budget.project_id is not None and budget.project_id != project_id:
            continue
        status = await budget_status(db, tenant_id, budget)
        if status["status"] == "exceeded":
            return status
    return None
