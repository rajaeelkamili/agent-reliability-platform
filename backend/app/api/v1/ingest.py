from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import Principal, require_ingest
from app.db.session import get_db
from app.schemas.ingest import IngestBatchRequest, IngestBatchResponse
from app.services.ingestion import IdempotencyConflict, IngestConflict, ingest_batch

router = APIRouter(prefix="/ingest", tags=["ingestion"])


@router.post("/traces", response_model=IngestBatchResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_traces(
    payload: IngestBatchRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    principal: Principal = Depends(require_ingest),
    db: AsyncSession = Depends(get_db),
):
    if len(payload.traces) > settings.max_ingest_batch_size:
        raise HTTPException(
            status_code=413,
            detail=(
                f"batch contains {len(payload.traces)} traces; limit is "
                f"{settings.max_ingest_batch_size}"
            ),
        )
    try:
        response, _replay = await ingest_batch(
            db,
            principal.tenant_id,
            principal.project_id,
            idempotency_key,
            payload,
        )
    except (IdempotencyConflict, IngestConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return response
