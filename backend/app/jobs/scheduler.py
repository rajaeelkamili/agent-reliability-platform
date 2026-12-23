"""Run retention, archive expiry and cold-archive verification on a cadence.

The API is a request/response service and the worker only consumes queued jobs,
so scheduled maintenance needs its own process. This loop runs each enabled job
at most once per interval, catches failures so one bad run does not stop the
others, and logs a structured summary without payloads or secrets.

Configure with ``RETENTION_INTERVAL_SECONDS``,
``ARCHIVE_EXPIRE_INTERVAL_SECONDS`` and ``ARCHIVE_VERIFY_INTERVAL_SECONDS``
(``0`` disables a job). Jobs still honour their own gates: retention skips when
``RETENTION_ENABLED`` is false, and archive jobs skip when archiving is disabled.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.config import settings
from app.core.logging import configure_logging
from app.jobs import archive_expire, archive_verify, retention


@dataclass(frozen=True)
class JobSpec:
    name: str
    interval_seconds: int
    runner: Callable[[], Awaitable[dict]]


async def _run_retention() -> dict:
    return await retention._run(None, False)


async def _run_archive_verify() -> dict:
    return await archive_verify._run(None)


async def _run_archive_expire() -> dict:
    return await archive_expire._run(None, False)


def job_specs() -> list[JobSpec]:
    specs: list[JobSpec] = []
    if settings.retention_interval_seconds > 0:
        specs.append(
            JobSpec("retention", settings.retention_interval_seconds, _run_retention)
        )
    if settings.archive_retention_days > 0 and settings.archive_expire_interval_seconds > 0:
        specs.append(
            JobSpec(
                "archive_expire",
                settings.archive_expire_interval_seconds,
                _run_archive_expire,
            )
        )
    if settings.archive_verify_interval_seconds > 0:
        specs.append(
            JobSpec(
                "archive_verify",
                settings.archive_verify_interval_seconds,
                _run_archive_verify,
            )
        )
    return specs


def due_jobs(
    specs: list[JobSpec], last_runs: dict[str, float], now: float
) -> list[JobSpec]:
    """Jobs whose interval has elapsed since their last run."""
    return [
        spec
        for spec in specs
        if now - last_runs.get(spec.name, now) >= spec.interval_seconds
    ]


async def run_once(spec: JobSpec, logger: logging.Logger) -> None:
    started = time.monotonic()
    try:
        result = await spec.runner()
        logger.info(
            "scheduled job complete",
            extra={
                "job": spec.name,
                "duration_ms": round((time.monotonic() - started) * 1000, 1),
                "result": result,
            },
        )
    except Exception:
        logger.exception(
            "scheduled job failed",
            extra={
                "job": spec.name,
                "duration_ms": round((time.monotonic() - started) * 1000, 1),
            },
        )


async def run_forever(stop: asyncio.Event | None = None) -> None:
    logger = logging.getLogger("aether.scheduler")
    specs = job_specs()
    if not specs:
        logger.warning("scheduler has no enabled jobs; waiting for shutdown")
        if stop is None:
            await asyncio.Event().wait()
        else:
            await stop.wait()
        return

    now = time.monotonic()
    last_runs = {
        spec.name: (0.0 if settings.scheduler_run_on_start else now) for spec in specs
    }

    logger.info(
        "scheduler started",
        extra={
            "jobs": [
                {"name": spec.name, "interval_seconds": spec.interval_seconds}
                for spec in specs
            ]
        },
    )

    while stop is None or not stop.is_set():
        for spec in due_jobs(specs, last_runs, time.monotonic()):
            await run_once(spec, logger)
            last_runs[spec.name] = time.monotonic()

        now = time.monotonic()
        waits = [
            max(0.0, spec.interval_seconds - (now - last_runs[spec.name]))
            for spec in specs
        ]
        # Cap the sleep so a system clock jump or config reload cannot park the
        # loop for a day, and so stop events are observed promptly.
        delay = max(1.0, min(min(waits), 60.0))
        try:
            if stop is None:
                await asyncio.sleep(delay)
            else:
                await asyncio.wait_for(stop.wait(), timeout=delay)
        except TimeoutError:
            continue


def main() -> None:
    configure_logging()
    try:
        asyncio.run(run_forever())
    except KeyboardInterrupt:
        logging.getLogger("aether.scheduler").info("scheduler stopped")


if __name__ == "__main__":
    main()
