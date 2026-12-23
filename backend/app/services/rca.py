from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.entities import Failure
from app.models.trace import AgentTrace, Span

ERROR_STATUSES = {"error", "failed", "timeout", "cancelled"}


def _confidence(samples: int) -> str:
    if samples >= 20:
        return "high"
    if samples >= 5:
        return "medium"
    return "low"


async def _trace_report(
    db: AsyncSession, tenant_id: uuid.UUID, trace_id: uuid.UUID
) -> dict[str, Any]:
    trace = (
        await db.execute(
            select(AgentTrace)
            .where(AgentTrace.id == trace_id, AgentTrace.tenant_id == tenant_id)
            .options(selectinload(AgentTrace.spans))
        )
    ).scalar_one_or_none()
    if trace is None:
        raise ValueError("trace not found")

    failures = list(
        (
            await db.execute(
                select(Failure).where(
                    Failure.tenant_id == tenant_id, Failure.trace_id == trace_id
                )
            )
        )
        .scalars()
        .all()
    )
    failed_spans = [span for span in trace.spans if span.status in ERROR_STATUSES]
    slowest = sorted(
        (span for span in trace.spans if span.latency_ms is not None),
        key=lambda span: float(span.latency_ms or 0.0),
        reverse=True,
    )[:5]

    hypotheses: list[dict[str, Any]] = []
    if failed_spans:
        by_name: dict[str, list[Span]] = {}
        for span in failed_spans:
            by_name.setdefault(span.name, []).append(span)
        for name, spans in by_name.items():
            hypotheses.append(
                {
                    "id": f"failed-span:{name}",
                    "title": f"Span '{name}' failed in this trace",
                    "category": "span_failure",
                    "confidence": "high",
                    "score": len(spans),
                    "evidence": {
                        "span_ids": [str(span.id) for span in spans],
                        "statuses": sorted({span.status for span in spans}),
                        "kinds": sorted({span.kind for span in spans}),
                        "models": sorted({span.model for span in spans if span.model}),
                        "errors": [span.error for span in spans if span.error][:5],
                    },
                    "caveat": "This is a direct observation for this trace, not a causal proof.",
                }
            )
    if failures:
        hypotheses.append(
            {
                "id": "recorded-failures",
                "title": "Failure detector recorded one or more failures",
                "category": "failure_taxonomy",
                "confidence": "high",
                "score": len(failures),
                "evidence": {
                    "types": [failure.type for failure in failures],
                    "severities": [failure.severity for failure in failures],
                    "descriptions": [failure.description for failure in failures][:5],
                },
                "caveat": "Failure detection is rule-based and may miss unclassified failures.",
            }
        )
    if slowest and trace.spans:
        total = sum(float(span.latency_ms or 0.0) for span in trace.spans) or 1.0
        top = slowest[0]
        hypotheses.append(
            {
                "id": f"latency:{top.name}",
                "title": f"Span '{top.name}' is the slowest contributor",
                "category": "latency",
                "confidence": _confidence(len(trace.spans)),
                "score": round(float(top.latency_ms or 0.0), 2),
                "evidence": {
                    "span_id": str(top.id),
                    "kind": top.kind,
                    "model": top.model,
                    "latency_ms": top.latency_ms,
                    "share_of_span_latency": round(float(top.latency_ms or 0.0) / total, 4),
                    "slowest": [
                        {"name": span.name, "latency_ms": span.latency_ms}
                        for span in slowest
                    ],
                },
                "caveat": (
                    "Latency share is descriptive; overlapping spans can distort attribution."
                ),
            }
        )
    if not trace.is_complete:
        hypotheses.append(
            {
                "id": "incomplete-trace",
                "title": "Trace is incomplete; late spans may change the diagnosis",
                "category": "data_quality",
                "confidence": "medium",
                "score": 1,
                "evidence": {"is_complete": trace.is_complete},
                "caveat": "Re-run the analysis after the trace is finalized.",
            }
        )

    hypotheses.sort(key=lambda item: float(item["score"]), reverse=True)
    return {
        "scope": "trace",
        "trace_id": trace.id,
        "window_hours": None,
        "generated_at": datetime.now(UTC),
        "baseline": {
            "trace_status": trace.status,
            "span_count": len(trace.spans),
            "failed_spans": len(failed_spans),
            "recorded_failures": len(failures),
        },
        "hypotheses": hypotheses,
        "evidence": {
            "trace_id": str(trace.id),
            "agent_name": trace.agent_name,
            "status": trace.status,
            "is_complete": trace.is_complete,
            "total_tokens": trace.total_tokens,
            "total_cost_usd": trace.total_cost_usd,
        },
    }


async def _tenant_report(
    db: AsyncSession, tenant_id: uuid.UUID, window_hours: int
) -> dict[str, Any]:
    window_start = datetime.now(UTC) - timedelta(hours=window_hours)

    agent_rows = (
        await db.execute(
            select(
                AgentTrace.agent_name,
                func.count(),
                func.count().filter(AgentTrace.status == "failed"),
                func.count().filter(AgentTrace.status == "completed"),
            )
            .where(
                AgentTrace.tenant_id == tenant_id,
                AgentTrace.started_at >= window_start,
            )
            .group_by(AgentTrace.agent_name)
        )
    ).all()

    span_rows = (
        await db.execute(
            select(
                Span.model,
                func.count(),
                func.count().filter(Span.status.in_(ERROR_STATUSES)),
                func.percentile_cont(0.95).within_group(Span.latency_ms),
            )
            .join(AgentTrace, AgentTrace.id == Span.trace_id)
            .where(
                Span.tenant_id == tenant_id,
                AgentTrace.started_at >= window_start,
            )
            .group_by(Span.model)
        )
    ).all()

    failure_rows = (
        await db.execute(
            select(Failure.type, func.count())
            .where(Failure.tenant_id == tenant_id, Failure.detected_at >= window_start)
            .group_by(Failure.type)
        )
    ).all()

    total_finished = sum(int(completed) + int(failed) for _, _, failed, completed in agent_rows)
    total_failed = sum(int(failed) for _, _, failed, _ in agent_rows)
    baseline_error_rate = (total_failed / total_finished) if total_finished else 0.0

    hypotheses: list[dict[str, Any]] = []
    for agent_name, total, failed, completed in agent_rows:
        finished = int(failed) + int(completed)
        if finished == 0:
            continue
        error_rate = int(failed) / finished
        if error_rate <= baseline_error_rate or int(failed) == 0:
            continue
        score = (error_rate - baseline_error_rate) * math.log1p(finished)
        hypotheses.append(
            {
                "id": f"agent:{agent_name}",
                "title": f"Agent '{agent_name}' has an elevated failure rate",
                "category": "agent_failure_rate",
                "confidence": _confidence(finished),
                "score": round(score, 4),
                "evidence": {
                    "agent_name": agent_name,
                    "total_traces": int(total),
                    "finished": finished,
                    "failed": int(failed),
                    "completed": int(completed),
                    "error_rate": round(error_rate, 4),
                    "baseline_error_rate": round(baseline_error_rate, 4),
                },
                "caveat": "Association only; inspect traces and run a controlled experiment.",
            }
        )

    for model, calls, errors, p95 in span_rows:
        calls = int(calls)
        errors = int(errors)
        if calls == 0 or errors == 0:
            continue
        error_rate = errors / calls
        if error_rate <= baseline_error_rate:
            continue
        score = (error_rate - baseline_error_rate) * math.log1p(calls)
        hypotheses.append(
            {
                "id": f"model:{model or 'unknown'}",
                "title": f"Model '{model or 'unknown'}' has an elevated span error rate",
                "category": "model_error_rate",
                "confidence": _confidence(calls),
                "score": round(score, 4),
                "evidence": {
                    "model": model or "unknown",
                    "calls": calls,
                    "errors": errors,
                    "error_rate": round(error_rate, 4),
                    "baseline_error_rate": round(baseline_error_rate, 4),
                    "latency_p95_ms": round(float(p95 or 0.0), 2),
                },
                "caveat": "Association only; span status can reflect upstream failures.",
            }
        )

    if not hypotheses:
        hypotheses.append(
            {
                "id": "no-dominant-anomaly",
                "title": "No dominant anomaly detected in the window",
                "category": "baseline",
                "confidence": _confidence(total_finished),
                "score": 0.0,
                "evidence": {
                    "total_finished": total_finished,
                    "total_failed": total_failed,
                    "baseline_error_rate": round(baseline_error_rate, 4),
                },
                "caveat": "Absence of an anomaly in this window is not proof of health.",
            }
        )

    hypotheses.sort(key=lambda item: float(item["score"]), reverse=True)
    return {
        "scope": "tenant",
        "trace_id": None,
        "window_hours": window_hours,
        "generated_at": datetime.now(UTC),
        "baseline": {
            "total_finished": total_finished,
            "total_failed": total_failed,
            "baseline_error_rate": round(baseline_error_rate, 4),
        },
        "hypotheses": hypotheses,
        "evidence": {
            "agents": [
                {
                    "agent_name": name,
                    "total": int(total),
                    "failed": int(failed),
                    "completed": int(completed),
                }
                for name, total, failed, completed in agent_rows
            ],
            "models": [
                {
                    "model": model or "unknown",
                    "calls": int(calls),
                    "errors": int(errors),
                    "latency_p95_ms": round(float(p95 or 0.0), 2),
                }
                for model, calls, errors, p95 in span_rows
            ],
            "failures": {failure_type: int(count) for failure_type, count in failure_rows},
        },
    }


async def report(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    window_hours: int = 24,
    trace_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    if trace_id is not None:
        return await _trace_report(db, tenant_id, trace_id)
    return await _tenant_report(db, tenant_id, window_hours)
