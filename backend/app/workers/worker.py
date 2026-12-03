"""Worker entrypoint: consume evaluation and benchmark jobs from Redis Streams.

Run with::

    python -m app.workers.worker

Jobs are acknowledged only after the service function returns. A crashing job is
left pending in the consumer group so it can be inspected or reclaimed; there is no
automatic retry loop yet (see docs/IMPLEMENTATION_PLAN.md).
"""

from __future__ import annotations

import asyncio
import logging

from app.config import settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal, set_tenant_context
from app.workers.queue import Job, JobQueue
from app.workers.runner import process_job

configure_logging()
logger = logging.getLogger("aether.worker")


async def process_fields(fields: dict[str, str]) -> None:
    job = Job.from_fields(fields)
    async with SessionLocal() as db:
        await set_tenant_context(db, job.tenant_id)
        await process_job(db, job.kind, job.tenant_id, job.run_id)
    logger.info("job complete", extra={"job_id": str(job.job_id), "kind": job.kind})


async def serve_forever() -> None:
    queue = JobQueue.from_settings(settings)
    await queue.ensure_group()
    logger.info(
        "worker started",
        extra={"stream": settings.worker_stream, "group": settings.worker_group},
    )
    try:
        while True:
            entries = await queue.read(
                block_ms=settings.worker_block_ms,
                count=settings.worker_batch_size,
            )
            for entry_id, fields in entries:
                try:
                    await process_fields(fields)
                except Exception:
                    logger.exception("job failed", extra={"entry_id": entry_id})
                else:
                    await queue.ack(entry_id)
    finally:
        await queue.close()


def main() -> None:
    try:
        asyncio.run(serve_forever())
    except KeyboardInterrupt:
        logger.info("worker stopped")


if __name__ == "__main__":
    main()
