"""Report telemetry load against ADR 0001's columnar-store triggers.

Usage (from ``backend``):::

    python scripts/clickhouse_trigger_report.py
    python scripts/clickhouse_trigger_report.py --url postgresql://arp@localhost/arp

The report runs real queries against the configured database. It prints the
measured ingest rate, a p95 sample of the trace-list query, and the telemetry
table size, then evaluates the ADR thresholds. No ClickHouse service is
contacted or deployed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import asyncpg
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.services.capacity import evaluate_capacity  # noqa: E402


def _asyncpg_url(url: str) -> str:
    parsed = make_url(url)
    return parsed.set(drivername="postgresql").render_as_string(hide_password=False)


def _p95(samples: list[float]) -> float:
    ordered = sorted(samples)
    index = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return ordered[index]


async def measure(url: str) -> dict:
    conn = await asyncpg.connect(url)
    try:
        now = await conn.fetchval("SELECT now()")
        telemetry_bytes = int(
            await conn.fetchval(
                "SELECT pg_total_relation_size('spans') "
                "+ pg_total_relation_size('agent_traces')"
            )
            or 0
        )
        spans_14d = int(
            await conn.fetchval(
                "SELECT count(*) FROM spans WHERE started_at >= now() - interval '14 days'"
            )
            or 0
        )
        first_span = await conn.fetchval("SELECT min(started_at) FROM spans")
        if first_span is None:
            observed_days = 0.0
        else:
            observed_days = min(
                14.0, max(0.0, (now - first_span).total_seconds() / 86_400)
            )
        window_seconds = max(observed_days * 86_400, 3_600)
        spans_per_second = spans_14d / window_seconds

        latencies: list[float] = []
        for _ in range(10):
            started = time.perf_counter()
            await conn.fetch(
                "SELECT id, agent_name, status, started_at "
                "FROM agent_traces ORDER BY started_at DESC LIMIT 50"
            )
            latencies.append((time.perf_counter() - started) * 1000)

        archives = int(
            await conn.fetchval("SELECT count(*) FROM telemetry_archives") or 0
        )
        measured = {
            "measured_at": datetime.now(UTC).isoformat(),
            "telemetry_bytes": telemetry_bytes,
            "spans_14d": spans_14d,
            "observed_days": round(observed_days, 2),
            "spans_per_second": round(spans_per_second, 3),
            "p95_trace_list_ms": round(_p95(latencies), 2),
            "archive_objects": archives,
        }
        return {
            "measured": measured,
            "decision": evaluate_capacity(
                spans_per_second=spans_per_second,
                observed_days=observed_days,
                p95_query_ms=measured["p95_trace_list_ms"],
                telemetry_bytes=telemetry_bytes,
            ),
        }
    finally:
        await conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Measure telemetry load against the ADR 0001 triggers"
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("DATABASE_URL"),
        help="database URL (defaults to DATABASE_URL)",
    )
    args = parser.parse_args()
    if not args.url:
        raise SystemExit("set DATABASE_URL or pass --url")

    report = asyncio.run(measure(_asyncpg_url(args.url)))
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
