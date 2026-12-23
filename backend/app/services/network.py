"""Steps each agent goes through in a period, and where its failed runs stopped."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.trace import AgentTrace, Span
from app.schemas.analytics import Network, NetworkLine, NetworkStop
from app.services.overview import WINDOWS

# These spans wrap other steps, so they are only shown when an agent records nothing else.
WRAPPERS = ("agent", "chain")
MAX_STOPS = 12


async def network(
    db: AsyncSession, tenant_id: uuid.UUID, window: str, now: datetime | None = None
) -> Network:
    end = now or datetime.now(UTC)
    start = end - timedelta(hours=WINDOWS[window][0])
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
                func.count(),
                func.count().filter(AgentTrace.status == "failed"),
            )
            .where(in_window)
            .group_by(AgentTrace.agent_name)
        )
    ).all()

    ordered = (
        select(
            AgentTrace.agent_name,
            Span.trace_id,
            Span.name,
            Span.latency_ms,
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

    by_agent = defaultdict(list)
    for row in steps:
        by_agent[row[0]].append(row)

    lines = []
    for agent, runs, failed in totals:
        rows = [row for row in by_agent[agent] if not row[2]] or by_agent[agent]
        kept = sorted(rows, key=lambda row: (-len(failures[(agent, row[1])]), -row[3], row[1]))
        kept = sorted(kept[:MAX_STOPS], key=lambda row: (row[4], row[1]))
        stops = []
        for _, name, _, visits, _, p95 in kept:
            stopped_here = failures[(agent, name)]
            stops.append(
                NetworkStop(
                    name=name,
                    runs=visits,
                    stopped=len(stopped_here),
                    latency_p95_ms=round(float(p95), 2) if p95 is not None else None,
                    last_stopped_trace_id=max(stopped_here)[1] if stopped_here else None,
                )
            )
        lines.append(
            NetworkLine(
                agent_name=agent,
                runs=runs,
                failed=failed,
                unlocated=failed - sum(stop.stopped for stop in stops),
                hidden_stops=len(rows) - len(stops),
                stops=stops,
            )
        )
    lines.sort(key=lambda line: (-line.failed, -line.runs, line.agent_name))
    return Network(start=start, end=end, lines=lines)
