from __future__ import annotations

import uuid

from app.config import settings
from app.workers.queue import JOB_INGEST, Job, JobQueue


async def _enqueue(job: Job) -> str:
    queue = JobQueue.from_settings(settings)
    try:
        return await queue.enqueue(job)
    finally:
        await queue.close()


async def enqueue_run(kind: str, tenant_id: uuid.UUID, run_id: uuid.UUID) -> str:
    """Publish a run to the worker stream and return the Redis entry id.

    Raises if Redis is unavailable; callers should surface that as a 503 rather
    than silently leaving a run queued with no consumer.
    """
    return await _enqueue(
        Job(kind=kind, tenant_id=tenant_id, run_id=run_id, job_id=uuid.uuid4())
    )


async def enqueue_ingest(tenant_id: uuid.UUID, batch_id: uuid.UUID) -> str:
    """Publish a queued ingest batch. The payload stays in PostgreSQL."""
    return await _enqueue(
        Job(kind=JOB_INGEST, tenant_id=tenant_id, run_id=batch_id, job_id=uuid.uuid4())
    )
