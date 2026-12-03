from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageParams, fetch_page
from app.models.entities import Failure
from app.models.trace import AgentTrace, Span

TIMEOUT_MS = 30000
UNCERTAINTY_MARKERS = ("i don't know", "not sure", "cannot determine", "unable to determine")


async def detect_for_trace(
    db: AsyncSession, tenant_id: uuid.UUID, trace_id: uuid.UUID
) -> list[Failure]:
    trace = (
        await db.execute(
            select(AgentTrace).where(
                AgentTrace.id == trace_id, AgentTrace.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if trace is None:
        return []

    spans = list(
        (
            await db.execute(
                select(Span).where(Span.trace_id == trace_id, Span.tenant_id == tenant_id)
            )
        )
        .scalars()
        .all()
    )
    candidates: list[Failure] = []

    def add(span: Span | None, failure_type: str, severity: str, description: str, evidence: dict):
        fingerprint = f"{trace.id}:{span.id if span else 'trace'}:{failure_type}"
        candidates.append(
            Failure(
                tenant_id=tenant_id,
                trace_id=trace.id,
                span_id=span.id if span else None,
                type=failure_type,
                fingerprint=fingerprint,
                severity=severity,
                description=description,
                evidence=evidence,
            )
        )

    for span in spans:
        if span.status and span.status.lower() in {"error", "failed", "failure"}:
            add(
                span,
                "tool_failure" if span.kind == "tool" else "span_error",
                "high",
                f"Span '{span.name}' failed: {span.error or span.status}",
                {"span": str(span.id), "kind": span.kind, "error": span.error},
            )
        if span.latency_ms is not None and span.latency_ms > TIMEOUT_MS:
            add(
                span,
                "timeout",
                "medium",
                f"Span '{span.name}' exceeded timeout ({span.latency_ms:.0f}ms)",
                {"span": str(span.id), "latency_ms": span.latency_ms},
            )
        if span.kind == "llm" and span.output:
            text = str(span.output).lower()
            if any(marker in text for marker in UNCERTAINTY_MARKERS):
                add(
                    span,
                    "uncertainty_marker",
                    "low",
                    f"Heuristic: LLM span '{span.name}' contains an uncertainty marker",
                    {"span": str(span.id), "heuristic": True},
                )

    if trace.status == "failed":
        add(
            None,
            "agent_failure",
            "high",
            f"Agent trace '{trace.agent_name}' ended in failed state",
            {"trace": str(trace.id)},
        )

    if not candidates:
        return []

    existing = set(
        (
            await db.execute(
                select(Failure.fingerprint).where(
                    Failure.tenant_id == tenant_id,
                    Failure.fingerprint.in_([candidate.fingerprint for candidate in candidates]),
                )
            )
        )
        .scalars()
        .all()
    )
    new_failures = [candidate for candidate in candidates if candidate.fingerprint not in existing]
    for failure in new_failures:
        db.add(failure)
    await db.commit()
    for failure in new_failures:
        await db.refresh(failure)
    return new_failures


async def detect_all(db: AsyncSession, tenant_id: uuid.UUID) -> list[Failure]:
    trace_ids = list(
        (await db.execute(select(AgentTrace.id).where(AgentTrace.tenant_id == tenant_id)))
        .scalars()
        .all()
    )
    found: list[Failure] = []
    for trace_id in trace_ids:
        found.extend(await detect_for_trace(db, tenant_id, trace_id))
    return found


async def list_failures(
    db: AsyncSession, tenant_id: uuid.UUID, failure_type: str | None = None, limit: int = 100
) -> list[Failure]:
    stmt = select(Failure).where(Failure.tenant_id == tenant_id)
    if failure_type:
        stmt = stmt.where(Failure.type == failure_type)
    stmt = stmt.order_by(Failure.detected_at.desc()).limit(limit)
    return list((await db.execute(stmt)).scalars().all())


async def list_failures_page(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    params: PageParams,
    failure_type: str | None = None,
) -> tuple[list[Failure], int]:
    stmt = select(Failure).where(Failure.tenant_id == tenant_id)
    if failure_type:
        stmt = stmt.where(Failure.type == failure_type)
    stmt = stmt.order_by(Failure.detected_at.desc())
    return await fetch_page(db, stmt, params)
