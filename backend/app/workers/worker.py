"""Worker entrypoint: consume ingest, evaluation and benchmark jobs from Redis.

Run with::

    python -m app.workers.worker

A job is acknowledged only after the service function returns. Failures are
re-published with an incremented attempt count and, after `WORKER_MAX_ATTEMPTS`,
copied to the dead-letter stream with the error. Re-publishing is at-least-once;
ingest batches and run ids make reprocessing safe.
"""

from __future__ import annotations

import asyncio
import logging
import time

from app.config import settings
from app.core.logging import configure_logging
from app.core.metrics import WORKER_JOB_DURATION, WORKER_JOBS
from app.db.session import SessionLocal, set_tenant_context
from app.workers.queue import Job, JobQueue
from app.workers.runner import process_job

configure_logging()
logger = logging.getLogger("aether.worker")

OUTCOME_COMPLETED = "completed"


async def process_fields(fields: dict[str, str]) -> None:
    job = Job.from_fields(fields)
    async with SessionLocal() as db:
        await set_tenant_context(db, job.tenant_id)
        await process_job(db, job.kind, job.tenant_id, job.run_id)
    logger.info(
        "job complete",
        extra={"job_id": str(job.job_id), "kind": job.kind, "attempt": job.attempts + 1},
    )


async def handle_entry(queue: JobQueue, entry_id: str, fields: dict[str, str]) -> str:
    """Process one stream entry, then acknowledge, retry or dead-letter it."""
    kind = str(fields.get("kind") or "unknown")
    started = time.monotonic()
    try:
        await process_fields(fields)
    except Exception as exc:
        outcome = await queue.fail(
            entry_id,
            fields,
            error=str(exc),
            max_attempts=settings.worker_max_attempts,
            backoff_ms=settings.worker_retry_backoff_ms,
        )
        WORKER_JOBS.labels(kind=kind, outcome=outcome).inc()
        logger.exception(
            "job failed",
            extra={
                "entry_id": entry_id,
                "kind": kind,
                "attempt": int(fields.get("attempts") or 0) + 1,
                "outcome": outcome,
            },
        )
        return outcome
    else:
        await queue.ack(entry_id)
        WORKER_JOBS.labels(kind=kind, outcome=OUTCOME_COMPLETED).inc()
        return OUTCOME_COMPLETED
    finally:
        WORKER_JOB_DURATION.labels(kind=kind).observe(time.monotonic() - started)


async def serve_forever() -> None:
    queue = JobQueue.from_settings(settings)
    await queue.ensure_group()
    logger.info(
        "worker started",
        extra={
            "stream": settings.worker_stream,
            "group": settings.worker_group,
            "dead_letter_stream": settings.worker_dead_letter_stream,
        },
    )
    try:
        while True:
            entries = await queue.read(
                block_ms=settings.worker_block_ms,
                count=settings.worker_batch_size,
            )
            for entry_id, fields in entries:
                try:
                    await handle_entry(queue, entry_id, fields)
                except Exception:
                    logger.exception(
                        "could not record job failure", extra={"entry_id": entry_id}
                    )
    finally:
        await queue.close()


def main() -> None:
    if settings.prometheus_enabled:
        # Prometheus scrapes the worker directly; the API's /metrics only covers
        # the API process.
        from prometheus_client import start_http_server

        start_http_server(settings.worker_metrics_port)
        logger.info("worker metrics", extra={"port": settings.worker_metrics_port})
    try:
        asyncio.run(serve_forever())
    except KeyboardInterrupt:
        logger.info("worker stopped")


if __name__ == "__main__":
    main()
