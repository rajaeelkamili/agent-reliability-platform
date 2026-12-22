from __future__ import annotations

import asyncio
import logging

from app.config import settings
from app.jobs.scheduler import JobSpec, due_jobs, job_specs, run_once


async def _noop() -> dict:
    return {"ok": True}


def test_job_specs_skip_disabled_intervals(monkeypatch):
    monkeypatch.setattr(settings, "retention_interval_seconds", 3600)
    monkeypatch.setattr(settings, "archive_verify_interval_seconds", 0)

    assert [spec.name for spec in job_specs()] == ["retention"]


def test_due_jobs_waits_for_the_interval():
    specs = [JobSpec("retention", 60, _noop)]

    assert due_jobs(specs, {"retention": 100.0}, 159.0) == []
    assert due_jobs(specs, {"retention": 100.0}, 160.0) == specs
    # A freshly started process has no recorded run; it waits one interval.
    assert due_jobs(specs, {}, 1_000.0) == []


def test_run_once_logs_failures_without_raising(caplog):
    async def boom() -> dict:
        raise RuntimeError("database unavailable")

    spec = JobSpec("retention", 60, boom)
    with caplog.at_level(logging.ERROR, logger="aether.scheduler.test"):
        asyncio.run(run_once(spec, logging.getLogger("aether.scheduler.test")))

    assert "scheduled job failed" in caplog.text
    assert "database unavailable" in caplog.text
