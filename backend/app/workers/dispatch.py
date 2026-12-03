from __future__ import annotations

import uuid

from app.config import settings
from app.workers.queue import Job, JobQueue


async def enqueue_run(kind: str, tenant_id: uuid.UUID, run_id: uuid.UUID) -> str:
    """Publish a run to the worker stream and return the Redis entry id.

    Raises if Redis is unavailable; callers should surface that as a 503 rather
    than silently leaving a run queued with no consumer.
    """
    queue = JobQueue.from_settings(settings)
    try:
        return await queue.enqueue(
            Job(kind=kind, tenant_id=tenant_id, run_id=run_id, job_id=uuid.uuid4())
        )
    finally:
        await queue.close()
