from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_read
from app.core.pagination import PageParams, fetch_page, page_params
from app.db.session import get_db
from app.models.tenancy import AuditEvent
from app.schemas.audit import AuditEventRead
from app.schemas.pagination import Page

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=Page[AuditEventRead])
async def list_audit_events(
    params: PageParams = Depends(page_params),
    action: str | None = Query(None, max_length=128),
    resource_type: str | None = Query(None, max_length=64),
    resource_id: str | None = Query(None, max_length=128),
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    """List the caller's control-plane audit trail, newest first."""
    stmt = select(AuditEvent).where(AuditEvent.tenant_id == principal.tenant_id)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    if resource_type:
        stmt = stmt.where(AuditEvent.resource_type == resource_type)
    if resource_id:
        stmt = stmt.where(AuditEvent.resource_id == resource_id)
    stmt = stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())

    items, total = await fetch_page(db, stmt, params)
    return Page(
        items=[AuditEventRead.model_validate(item) for item in items],
        total=total,
        limit=params.limit,
        offset=params.offset,
    )
