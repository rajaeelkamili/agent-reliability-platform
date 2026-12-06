from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import benchmarking, evaluation, ingestion
from app.workers.queue import JOB_BENCHMARK, JOB_EVALUATE, JOB_INGEST


async def process_job(
    db: AsyncSession,
    kind: str,
    tenant_id: uuid.UUID,
    run_id: uuid.UUID,
) -> None:
    """Execute one job with the same service functions the synchronous API uses."""
    if kind == JOB_EVALUATE:
        await evaluation.run_eval(db, tenant_id, run_id)
        return
    if kind == JOB_BENCHMARK:
        await benchmarking.run_benchmark(db, tenant_id, run_id)
        return
    if kind == JOB_INGEST:
        await ingestion.process_batch(db, tenant_id, run_id)
        return
    raise ValueError(f"unknown job kind: {kind}")
