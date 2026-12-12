"""Prometheus metrics for the background worker.

The API exposes the default registry at `/metrics`; importing this module in the
worker process registers the same metric names there when it serves them, and
keeps the contracts in one place.
"""

from __future__ import annotations

from prometheus_client import Counter, Histogram

WORKER_JOBS = Counter(
    "aether_worker_jobs_total",
    "Worker job attempts by kind and outcome.",
    ("kind", "outcome"),
)

WORKER_JOB_DURATION = Histogram(
    "aether_worker_job_duration_seconds",
    "Wall-clock duration of a worker job attempt.",
    ("kind",),
    buckets=(0.05, 0.1, 0.5, 1, 2, 5, 10, 30, 60, 120, 300),
)

ARCHIVE_VERIFICATIONS = Counter(
    "aether_archive_verifications_total",
    "Cold archive integrity checks by outcome.",
    ("outcome",),
)
