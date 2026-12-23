"""Steps each agent goes through in a period, and where its failed runs stopped.

Counts are also given per time bucket, so the console can replay the period.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Integer, and_, case, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.trace import AgentTrace, Span
from app.schemas.analytics import Network, NetworkLine, NetworkStop, RunRow
from app.services.overview import WINDOWS, in_scope

# These spans wrap other steps, so they are only shown when an agent records nothing else.
WRAPPERS = ("agent", "chain")
MAX_STOPS = 12


async def network(
    db: AsyncSession, tenant_id: uuid.UUID, window: str, now: datetime | None = None
) -> Network:
    end = now or datetime.now(UTC)
    window_hours, bucket_hours = WINDOWS[window]
    start = end - timedelta(hours=window_hours)
    seconds = bucket_hours * 3600
    buckets = window_hours // bucket_hours
    bucket = cast(
        func.floor(func.extract("epoch", AgentTrace.started_at - start) / seconds), Integer
    )
    in_window = and_(
        AgentTrace.tenant_id == tenant_id,
        AgentTrace.started_at >= start,
        AgentTrace.started_at < end,
    )
    wrapper = Span.kind.in_(WRAPPERS)

    totals = (
        await db.execute(
            select(
                AgentTrace.agent_name,
                bucket.label("bucket"),
                func.count(),
                func.count().filter(AgentTrace.status == "failed"),
            )
            .where(in_window)
            .group_by(AgentTrace.agent_name, "bucket")
        )
    ).all()

    ordered = (
        select(
            AgentTrace.agent_name,
            Span.trace_id,
            Span.name,
            Span.latency_ms,
            bucket.label("bucket"),
            wrapper.label("wrapper"),
            func.row_number()
            .over(partition_by=Span.trace_id, order_by=(Span.started_at, Span.id))
            .label("position"),
        )
        .join(AgentTrace, AgentTrace.id == Span.trace_id)
        .where(in_window, Span.tenant_id == tenant_id)
        .subquery()
    )
    steps = (
        await db.execute(
            select(
                ordered.c.agent_name,
                ordered.c.name,
                func.bool_and(ordered.c.wrapper),
                func.count(ordered.c.trace_id.distinct()),
                func.avg(ordered.c.position),
                func.percentile_cont(0.95).within_group(ordered.c.latency_ms.asc()),
            ).group_by(ordered.c.agent_name, ordered.c.name)
        )
    ).all()

    visits = (
        await db.execute(
            select(
                ordered.c.agent_name,
                ordered.c.name,
                ordered.c.bucket,
                func.count(ordered.c.trace_id.distinct()),
            ).group_by(ordered.c.agent_name, ordered.c.name, ordered.c.bucket)
        )
    ).all()

    # A failed run stopped at its last failing step. Wrappers fail along with the step
    # they contain, so they only count when no inner step failed.
    stopped = (
        await db.execute(
            select(AgentTrace.agent_name, Span.name, Span.trace_id, AgentTrace.started_at)
            .join(AgentTrace, AgentTrace.id == Span.trace_id)
            .where(
                in_window,
                Span.tenant_id == tenant_id,
                AgentTrace.status == "failed",
                Span.status == "error",
            )
            .distinct(Span.trace_id)
            .order_by(Span.trace_id, case((wrapper, 1), else_=0), Span.started_at.desc(), Span.id)
        )
    ).all()
    failures: dict[tuple[str, str], list[tuple[datetime, uuid.UUID]]] = defaultdict(list)
    for agent, name, trace_id, started_at in stopped:
        failures[(agent, name)].append((started_at, trace_id))

    def empty() -> list[int]:
        return [0] * buckets

    runs_by_agent: dict[str, list[int]] = defaultdict(empty)
    failed_by_agent: dict[str, list[int]] = defaultdict(empty)
    for agent, index, runs, failed in totals:
        runs_by_agent[agent][index] = runs
        failed_by_agent[agent][index] = failed
    visits_by_step: dict[tuple[str, str], list[int]] = defaultdict(empty)
    for agent, name, index, runs in visits:
        visits_by_step[(agent, name)][index] = runs

    by_agent = defaultdict(list)
    for row in steps:
        by_agent[row[0]].append(row)

    lines = []
    for agent, agent_runs in runs_by_agent.items():
        rows = [row for row in by_agent[agent] if not row[2]] or by_agent[agent]
        kept = sorted(rows, key=lambda row: (-len(failures[(agent, row[1])]), -row[3], row[1]))
        kept = sorted(kept[:MAX_STOPS], key=lambda row: (row[4], row[1]))
        stops = []
        for _, name, _, step_runs, _, p95 in kept:
            stopped_here = failures[(agent, name)]
            stopped_by_bucket = empty()
            for started_at, _ in stopped_here:
                stopped_by_bucket[int((started_at - start).total_seconds() // seconds)] += 1
            stops.append(
                NetworkStop(
                    name=name,
                    runs=step_runs,
                    stopped=len(stopped_here),
                    latency_p95_ms=round(float(p95), 2) if p95 is not None else None,
                    last_stopped_trace_id=max(stopped_here)[1] if stopped_here else None,
                    runs_by_bucket=visits_by_step[(agent, name)],
                    stopped_by_bucket=stopped_by_bucket,
                )
            )
        agent_failed = sum(failed_by_agent[agent])
        lines.append(
            NetworkLine(
                agent_name=agent,
                runs=sum(agent_runs),
                failed=agent_failed,
                unlocated=agent_failed - sum(stop.stopped for stop in stops),
                hidden_stops=len(rows) - len(stops),
                stops=stops,
                runs_by_bucket=agent_runs,
                failed_by_bucket=failed_by_agent[agent],
            )
        )
    lines.sort(key=lambda line: (-line.failed, -line.runs, line.agent_name))
    return Network(start=start, end=end, bucket_hours=bucket_hours, lines=lines)


async def runs(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    window: str,
    *,
    agent: str | None = None,
    step: str | None = None,
    failed_only: bool = False,
    until: datetime | None = None,
    limit: int = 50,
) -> list[RunRow]:
    """Latest runs first. With a step, `failed_only` keeps the runs that stopped at it."""
    end = datetime.now(UTC)
    start = end - timedelta(hours=WINDOWS[window][0])
    stopped_at = (
        select(Span.name)
        .where(
            Span.trace_id == AgentTrace.id,
            Span.tenant_id == tenant_id,
            Span.status == "error",
            AgentTrace.status == "failed",
        )
        .order_by(case((Span.kind.in_(WRAPPERS), 1), else_=0), Span.started_at.desc(), Span.id)
        .limit(1)
        .correlate(AgentTrace)
        .scalar_subquery()
    )
    conditions: list[Any] = [
        AgentTrace.tenant_id == tenant_id,
        AgentTrace.started_at >= start,
        AgentTrace.started_at < min(end, until or end),
        *in_scope(agent, step),
    ]
    if failed_only:
        conditions.append(AgentTrace.status == "failed")
        if step is not None:
            conditions.append(stopped_at == step)
    duration = func.extract("epoch", AgentTrace.ended_at - AgentTrace.started_at) * 1000
    rows = await db.execute(
        select(
            AgentTrace.id,
            AgentTrace.agent_name,
            AgentTrace.status,
            AgentTrace.started_at,
            duration,
            AgentTrace.total_cost_usd,
            stopped_at,
        )
        .where(*conditions)
        .order_by(AgentTrace.started_at.desc(), AgentTrace.id)
        .limit(limit)
    )
    return [
        RunRow(
            id=trace_id,
            agent_name=name,
            status=status,
            started_at=started_at,
            duration_ms=round(float(length), 2) if length is not None else None,
            cost_usd=cost,
            stopped_at=stop,
        )
        for trace_id, name, status, started_at, length, cost, stop in rows.all()
    ]
