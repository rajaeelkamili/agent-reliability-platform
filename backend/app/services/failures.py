from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.trace import AgentTrace, Span
from app.models.entities import Failure


TIMEOUT_MS = 30000


async def detect_for_trace(db: AsyncSession, trace_id: uuid.UUID) -> list[Failure]:
    trace = await db.get(AgentTrace, trace_id)
    if not trace:
        return []
    # load spans
    res = await db.execute(select(Span).where(Span.trace_id == trace_id))
    spans = list(res.scalars().all())
    found: list[Failure] = []

    for s in spans:
        if s.status and s.status.lower() in {"error", "failed", "failure"}:
            f = Failure(trace_id=trace.id, span_id=s.id, type="tool_failure" if s.kind == "tool" else "span_error",
                        severity="high", description=f"Span '{s.name}' failed: {s.error or s.status}",
                        evidence={"span": str(s.id), "kind": s.kind, "error": s.error})
            db.add(f); found.append(f)
        if s.latency_ms is not None and s.latency_ms > TIMEOUT_MS:
            f = Failure(trace_id=trace.id, span_id=s.id, type="timeout", severity="medium",
                        description=f"Span '{s.name}' exceeded timeout ({s.latency_ms:.0f}ms)",
                        evidence={"span": str(s.id), "latency_ms": s.latency_ms})
            db.add(f); found.append(f)
        if s.kind == "llm" and s.output:
            # heuristic hallucination: output contains uncertainty markers
            text = str(s.output).lower()
            if any(w in text for w in ["i don't know", "not sure", "cannot determine", "hallucin"]):
                f = Failure(trace_id=trace.id, span_id=s.id, type="hallucination", severity="low",
                            description=f"Potential hallucination/uncertainty in LLM span '{s.name}'",
                            evidence={"span": str(s.id)})
                db.add(f); found.append(f)

    # trace-level: if failed status
    if trace.status == "failed":
        f = Failure(trace_id=trace.id, span_id=None, type="agent_failure", severity="high",
                    description=f"Agent trace '{trace.agent_name}' ended in failed state",
                    evidence={"trace": str(trace.id)})
        db.add(f); found.append(f)

    await db.commit()
    for f in found:
        await db.refresh(f)
    return found


async def detect_all(db: AsyncSession) -> list[Failure]:
    res = await db.execute(select(AgentTrace.id))
    ids = [r[0] for r in res.all()]
    out = []
    for tid in ids:
        out.extend(await detect_for_trace(db, tid))
    return out


async def list_failures(db: AsyncSession, failure_type: str | None = None, limit: int = 100) -> list[Failure]:
    stmt = select(Failure)
    if failure_type:
        stmt = stmt.where(Failure.type == failure_type)
    stmt = stmt.order_by(Failure.detected_at.desc()).limit(limit)
    return list((await db.execute(stmt)).scalars().all())
