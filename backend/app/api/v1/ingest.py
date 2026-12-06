from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, status
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import Principal, require_ingest, require_read
from app.db.session import get_db
from app.schemas.ingest import IngestBatchRequest, IngestBatchResponse
from app.services import ingestion
from app.services.ingestion import IdempotencyConflict, IngestConflict
from app.workers import dispatch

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

    queued = settings.async_ingestion
    try:
        response, replay = await ingestion.submit_batch(
            db,
            principal.tenant_id,
            principal.project_id,
            idempotency_key,
            payload,
            queued=queued,
        )
    except (IdempotencyConflict, IngestConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if queued and not replay:
        batch_id = uuid.UUID(response.batch_id)
        try:
            await dispatch.enqueue_ingest(principal.tenant_id, batch_id)
        except RedisError as exc:
            # Do not leave a batch that no worker will ever see. The client can
            # retry with the same Idempotency-Key once the queue is healthy.
            await ingestion.discard_batch(db, principal.tenant_id, batch_id)
            raise HTTPException(
                status_code=503,
                detail="Ingestion queue is unavailable; retry with the same Idempotency-Key",
            ) from exc

    return response


@router.get("/batches/{batch_id}", response_model=IngestBatchResponse)
async def get_ingest_batch(
    batch_id: uuid.UUID,
    principal: Principal = Depends(require_read),
    db: AsyncSession = Depends(get_db),
):
    response = await ingestion.get_batch(db, principal.tenant_id, batch_id)
    if response is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="batch not found")
    return response
