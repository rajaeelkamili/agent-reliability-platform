from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import Principal, require_admin, require_read
from app.db.session import get_db
from app.schemas.admin import (
    ArchivedTraceResponse,
    ArchiveList,
    ArchiveRead,
    ArchiveVerifyResponse,
    RetentionPolicyResponse,
    RetentionPolicyUpdate,
    RetentionRunRequest,
    RetentionRunResponse,
)
from app.schemas.traces import SpanRead, TraceRead
from app.services import archive as archive_svc
from app.services.audit import actor_from, record
from app.services.retention import (
    POLICY_FIELDS,
    get_or_create_policy,
    get_policy_row,
    policy_from_settings,
    policy_status,
    purge_tenant_effective,
)

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/retention", response_model=RetentionPolicyResponse)
async def get_retention_policy(
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    row = await get_policy_row(db, principal.tenant_id)
    return policy_status(policy_from_settings(settings), row)


@router.patch("/retention", response_model=RetentionPolicyResponse)
async def update_retention_policy(
    payload: RetentionPolicyUpdate,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    updates = payload.model_dump(exclude_unset=True)
    row = await get_or_create_policy(db, principal.tenant_id)

    for field in POLICY_FIELDS:
        if field in updates:
            setattr(row, field, updates[field])

    if "legal_hold" in updates and updates["legal_hold"] is not None:
        hold = bool(updates["legal_hold"])
        if hold and not row.legal_hold:
            row.legal_hold_set_at = datetime.now(UTC)
            row.legal_hold_set_by = str(principal.api_key_id or "admin")
        elif not hold:
            row.legal_hold_set_at = None
            row.legal_hold_set_by = None
            row.legal_hold_reason = None
        row.legal_hold = hold

    if "legal_hold_reason" in updates and row.legal_hold:
        row.legal_hold_reason = updates["legal_hold_reason"]

    await record(
        db,
        tenant_id=principal.tenant_id,
        actor=actor_from(principal),
        action="retention.policy_updated",
        resource_type="retention_policy",
        resource_id=row.id,
        metadata={
            "changes": {
                key: value
                for key, value in updates.items()
                if key in POLICY_FIELDS or key == "legal_hold"
            },
            "legal_hold": row.legal_hold,
        },
    )
    await db.commit()
    await db.refresh(row)
    return policy_status(policy_from_settings(settings), row)


@router.post("/retention/run", response_model=RetentionRunResponse)
async def run_retention(
    payload: RetentionRunRequest | None = None,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Apply the tenant's effective retention windows.

    The scheduled job (`python -m app.jobs.retention`) is gated by
    `RETENTION_ENABLED`; this endpoint is an explicit admin action and always runs.
    A legal hold returns zero purges for every table.
    """
    dry_run = payload.dry_run if payload else False
    result = await purge_tenant_effective(
        db,
        principal.tenant_id,
        policy_from_settings(settings),
        dry_run=dry_run,
        audit_actor=actor_from(principal),
        archive_store=archive_svc.archive_store(),
    )
    return RetentionRunResponse(
        dry_run=dry_run,
        policy=result["policy"],
        purged=result["counts"],
        legal_hold=result["legal_hold"],
        legal_hold_reason=result["legal_hold_reason"],
        archive=result["archive"],
    )


@router.get("/archive", response_model=ArchiveList)
async def list_archives(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    rows, total = await archive_svc.list_archives(
        db, principal.tenant_id, limit, offset
    )
    items: list[ArchiveRead] = []
    for row, expired_at in rows:
        item = ArchiveRead.model_validate(row)
        item.expired_at = expired_at
        items.append(item)
    return ArchiveList(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/archive/traces/{trace_id}", response_model=ArchivedTraceResponse)
async def get_archived_trace(
    trace_id: UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve one trace, with its spans, from cold storage.

    Resolves the trace through the append-only index and reads only the archive
    object that holds it. Archived payloads are returned from cold storage; they
    are not rehydrated into the hot tables.
    """
    store = archive_svc.archive_store()
    if store is None:
        raise HTTPException(409, "archive storage is disabled")
    try:
        found = await archive_svc.find_archived_trace(
            db, principal.tenant_id, trace_id, store
        )
    except archive_svc.ArchiveExpired:
        raise HTTPException(410, "archive object expired") from None
    except archive_svc.ArchiveUnavailable:
        raise HTTPException(503, "archive object unavailable") from None
    if found is None:
        raise HTTPException(404, "archived trace not found")
    row, trace, spans = found
    return ArchivedTraceResponse(
        archive=ArchiveRead.model_validate(row),
        trace=TraceRead.model_validate(trace),
        spans=[SpanRead.model_validate(span) for span in spans],
    )


@router.get("/archive/{archive_id}", response_model=ArchiveRead)
async def get_archive(
    archive_id: UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    row = await archive_svc.get_archive(db, principal.tenant_id, archive_id)
    if row is None:
        raise HTTPException(404, "archive not found")
    item = ArchiveRead.model_validate(row)
    item.expired_at = await archive_svc.expiration_for(
        db, principal.tenant_id, archive_id
    )
    return item


@router.post("/archive/{archive_id}/verify", response_model=ArchiveVerifyResponse)
async def verify_archive(
    archive_id: UUID,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Re-read the archived object and compare it with its manifest."""
    store = archive_svc.archive_store()
    if store is None:
        raise HTTPException(409, "archive storage is disabled")
    try:
        result = await archive_svc.verify_archive(
            db, principal.tenant_id, archive_id, store
        )
    except LookupError:
        raise HTTPException(404, "archive not found") from None
    except archive_svc.ArchiveExpired:
        raise HTTPException(410, "archive object expired") from None
    return ArchiveVerifyResponse(**result)
