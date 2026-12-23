"""Retention policies for high-volume, time-series data.

Registry and governance records (models, datasets, evaluators, SLOs, budgets) are kept.
Only operational history is purged: traces and their cascading spans/failures, run
results, routing decisions, idempotency records and resolved cost recommendations.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import set_tenant_context
from app.models.entities import (
    BenchmarkRun,
    CostRecommendation,
    EvalRun,
    Failure,
    IngestBatch,
    RoutingDecision,
)
from app.models.tenancy import TenantRetentionPolicy
from app.models.trace import AgentTrace
from app.services.archive import ArchiveResult, ArchiveStore, archive_tenant
from app.services.audit import Actor, record

POLICY_FIELDS = (
    "trace_days",
    "failure_days",
    "eval_run_days",
    "benchmark_run_days",
    "routing_decision_days",
    "ingest_batch_days",
    "cost_recommendation_days",
)


@dataclass(frozen=True)
class RetentionPolicy:
    trace_days: int | None = None
    failure_days: int | None = None
    eval_run_days: int | None = None
    benchmark_run_days: int | None = None
    routing_decision_days: int | None = None
    ingest_batch_days: int | None = None
    cost_recommendation_days: int | None = None

    @property
    def enabled(self) -> bool:
        return any(value is not None for value in asdict(self).values())

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def policy_from_settings(settings: Any) -> RetentionPolicy:
    """Build a policy from settings; a non-positive value means "keep forever"."""

    def _days(value: int) -> int | None:
        return value if value and value > 0 else None

    return RetentionPolicy(
        trace_days=_days(settings.retention_trace_days),
        failure_days=_days(settings.retention_failure_days),
        eval_run_days=_days(settings.retention_eval_run_days),
        benchmark_run_days=_days(settings.retention_benchmark_run_days),
        routing_decision_days=_days(settings.retention_routing_decision_days),
        ingest_batch_days=_days(settings.retention_ingest_batch_days),
        cost_recommendation_days=_days(settings.retention_cost_recommendation_days),
    )


async def get_policy_row(
    db: AsyncSession, tenant_id: uuid.UUID
) -> TenantRetentionPolicy | None:
    return (
        await db.execute(
            select(TenantRetentionPolicy).where(
                TenantRetentionPolicy.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()


async def get_or_create_policy(
    db: AsyncSession, tenant_id: uuid.UUID
) -> TenantRetentionPolicy:
    row = await get_policy_row(db, tenant_id)
    if row is None:
        row = TenantRetentionPolicy(tenant_id=tenant_id)
        db.add(row)
        await db.flush()
    return row


def resolve_policy(
    global_policy: RetentionPolicy, row: TenantRetentionPolicy | None
) -> RetentionPolicy:
    """Apply tenant overrides on top of the global policy.

    `None` inherits, `0` keeps forever, and a positive value is the day window.
    """

    def _pick(field: str) -> int | None:
        override = getattr(row, field) if row is not None else None
        if override is None:
            return getattr(global_policy, field)
        return override if override > 0 else None

    return RetentionPolicy(**{field: _pick(field) for field in POLICY_FIELDS})


def policy_status(
    global_policy: RetentionPolicy, row: TenantRetentionPolicy | None
) -> dict[str, Any]:
    effective = resolve_policy(global_policy, row)
    return {
        "global_policy": global_policy.as_dict(),
        "override": {
            field: getattr(row, field) if row is not None else None
            for field in POLICY_FIELDS
        },
        "effective": effective.as_dict(),
        "legal_hold": bool(row.legal_hold) if row is not None else False,
        "legal_hold_reason": row.legal_hold_reason if row is not None else None,
        "legal_hold_set_at": row.legal_hold_set_at if row is not None else None,
        "legal_hold_set_by": row.legal_hold_set_by if row is not None else None,
        "updated_at": row.updated_at if row is not None else None,
    }


async def _purge(
    db: AsyncSession,
    model: Any,
    column: Any,
    tenant_id: uuid.UUID,
    cutoff: datetime,
    *criteria: Any,
) -> int:
    stmt = (
        delete(model)
        .where(model.tenant_id == tenant_id, column < cutoff, *criteria)
        .execution_options(synchronize_session=False)
    )
    result: Any = await db.execute(stmt)
    return int(result.rowcount or 0)


async def _count(
    db: AsyncSession,
    model: Any,
    column: Any,
    tenant_id: uuid.UUID,
    cutoff: datetime,
    *criteria: Any,
) -> int:
    stmt = select(func.count()).select_from(model).where(
        model.tenant_id == tenant_id, column < cutoff, *criteria
    )
    return int(await db.scalar(stmt) or 0)


async def purge_tenant(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    policy: RetentionPolicy,
    *,
    now: datetime | None = None,
    dry_run: bool = False,
    legal_hold: bool = False,
    archive_store: ArchiveStore | None = None,
) -> tuple[dict[str, int], ArchiveResult | None]:
    """Delete operational rows older than the policy window for one tenant.

    Returns the per-table count of rows that were (or would be) deleted plus the
    archive written for expired traces, if any. The caller owns the transaction;
    this function commits on success. A legal hold short-circuits the purge and
    reports zero for every table.
    """
    now = now or datetime.now(UTC)
    counts: dict[str, int] = {}
    await set_tenant_context(db, tenant_id)
    run = _count if dry_run else _purge
    recommendations = (CostRecommendation.status != "open",)

    plan = (
        ("failures", Failure, Failure.detected_at, policy.failure_days, ()),
        ("traces", AgentTrace, AgentTrace.started_at, policy.trace_days, ()),
        ("eval_runs", EvalRun, EvalRun.created_at, policy.eval_run_days, ()),
        ("benchmark_runs", BenchmarkRun, BenchmarkRun.created_at, policy.benchmark_run_days, ()),
        (
            "routing_decisions",
            RoutingDecision,
            RoutingDecision.created_at,
            policy.routing_decision_days,
            (),
        ),
        ("ingest_batches", IngestBatch, IngestBatch.created_at, policy.ingest_batch_days, ()),
        (
            "cost_recommendations",
            CostRecommendation,
            CostRecommendation.created_at,
            policy.cost_recommendation_days,
            recommendations,
        ),
    )

    if legal_hold:
        await db.rollback()
        return {entry[0]: 0 for entry in plan}, None

    archive: ArchiveResult | None = None
    if archive_store is not None and policy.trace_days is not None:
        archive = await archive_tenant(
            db,
            tenant_id,
            now - timedelta(days=policy.trace_days),
            archive_store,
            dry_run=dry_run,
        )

    for label, model, column, days, criteria in plan:
        if days is None:
            counts[label] = 0
            continue
        cutoff = now - timedelta(days=days)
        counts[label] = await run(db, model, column, tenant_id, cutoff, *criteria)

    if dry_run:
        await db.rollback()
    else:
        await db.commit()
    return counts, archive


async def purge_tenant_effective(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    global_policy: RetentionPolicy,
    *,
    now: datetime | None = None,
    dry_run: bool = False,
    audit_actor: Actor | None = None,
    archive_store: ArchiveStore | None = None,
) -> dict[str, Any]:
    """Resolve a tenant's overrides and legal hold, then purge (or count)."""
    await set_tenant_context(db, tenant_id)
    row = await get_policy_row(db, tenant_id)
    effective = resolve_policy(global_policy, row)
    # Snapshot the row before purging: purge_tenant rolls back (dry run) or commits,
    # and a rollback expires loaded attributes, so a later lazy access would raise.
    override = {
        field: getattr(row, field) if row is not None else None
        for field in POLICY_FIELDS
    }
    legal_hold = bool(row.legal_hold) if row is not None else False
    legal_hold_reason = row.legal_hold_reason if row is not None else None
    counts, archive = await purge_tenant(
        db,
        tenant_id,
        effective,
        now=now,
        dry_run=dry_run,
        legal_hold=legal_hold,
        archive_store=archive_store,
    )
    result = {
        "counts": counts,
        "policy": effective.as_dict(),
        "override": override,
        "legal_hold": legal_hold,
        "legal_hold_reason": legal_hold_reason,
        "archive": archive.summary() if archive is not None else None,
    }
    if audit_actor is not None:
        await record(
            db,
            tenant_id=tenant_id,
            actor=audit_actor,
            action="retention.run",
            resource_type="retention_policy",
            metadata={
                "dry_run": dry_run,
                "legal_hold": legal_hold,
                "counts": counts,
                "archive": (
                    {
                        "id": str(archive.id) if archive.id else None,
                        "trace_count": archive.trace_count,
                        "span_count": archive.span_count,
                        "size_bytes": archive.size_bytes,
                        "sha256": archive.sha256,
                        "dry_run": archive.dry_run,
                    }
                    if archive is not None
                    else None
                ),
            },
        )
        await db.commit()
    return result


async def purge_all_tenants(
    db: AsyncSession,
    policy: RetentionPolicy,
    *,
    now: datetime | None = None,
    dry_run: bool = False,
    archive_store: ArchiveStore | None = None,
) -> dict[str, dict[str, Any]]:
    """Run retention for every tenant. Used by the scheduled job."""
    from app.models.tenancy import Tenant

    tenant_ids = list((await db.execute(select(Tenant.id))).scalars().all())
    actor = Actor("system:retention-job")
    results: dict[str, dict[str, Any]] = {}
    for tenant_id in tenant_ids:
        results[str(tenant_id)] = await purge_tenant_effective(
            db,
            tenant_id,
            policy,
            now=now,
            dry_run=dry_run,
            audit_actor=actor,
            archive_store=archive_store,
        )
    return results
