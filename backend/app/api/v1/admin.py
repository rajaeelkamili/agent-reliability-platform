from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import Principal, require_admin
from app.db.session import get_db
from app.schemas.admin import RetentionRunRequest, RetentionRunResponse
from app.services.retention import policy_from_settings, purge_tenant

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/retention/run", response_model=RetentionRunResponse)
async def run_retention(
    payload: RetentionRunRequest | None = None,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Apply the configured retention windows to the caller's tenant.

    The scheduled job (`python -m app.jobs.retention`) is gated by
    `RETENTION_ENABLED`; this endpoint is an explicit admin action and always runs.
    """
    policy = policy_from_settings(settings)
    dry_run = payload.dry_run if payload else False
    purged = await purge_tenant(db, principal.tenant_id, policy, dry_run=dry_run)
    return RetentionRunResponse(dry_run=dry_run, policy=policy.as_dict(), purged=purged)
