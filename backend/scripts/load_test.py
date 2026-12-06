"""Closed-loop load test for a running AETHER API.

This is a measurement tool, not a test suite: it reports what the deployment
actually did. Run it against a disposable database, with the edge rate limit
raised or disabled, and publish the command, machine and results together.

Examples::

    python scripts/load_test.py --requests 2000 --concurrency 20 --mode ingest
    python scripts/load_test.py --requests 5000 --concurrency 50 --mode read \
        --api-key "$AETHER_API_KEY"

The script exits non-zero on any 5xx so it can gate a manual capacity check.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import statistics
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

import httpx


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(fraction * len(ordered)) - 1))
    return ordered[index]


def _ingest_payload(index: int) -> dict[str, Any]:
    return {
        "traces": [
            {
                "id": str(uuid.uuid4()),
                "agent_name": f"load-agent-{index % 5}",
                "status": "completed",
                "spans": [
                    {
                        "name": "plan",
                        "kind": "chain",
                        "started_at": "2026-01-01T00:00:00Z",
                        "ended_at": "2026-01-01T00:00:00.010Z",
                    },
                    {
                        "name": "call-model",
                        "kind": "llm",
                        "model": "gpt-4o-mini",
                        "tokens_input": 100,
                        "tokens_output": 25,
                        "cost_usd": 0.00003,
                    },
                ],
            }
        ]
    }


async def _request(
    client: httpx.AsyncClient,
    args: argparse.Namespace,
    run_id: str,
    index: int,
) -> tuple[int, float, str | None]:
    mode = args.mode
    if mode == "mixed":
        mode = "ingest" if index % 2 == 0 else "read"

    started = time.perf_counter()
    try:
        if mode == "ingest":
            response = await client.post(
                "/api/v1/ingest/traces",
                json=_ingest_payload(index),
                headers={"Idempotency-Key": f"{run_id}-{index}"},
            )
        else:
            response = await client.get("/api/v1/traces", params={"limit": args.read_limit})
        elapsed = (time.perf_counter() - started) * 1000
        return response.status_code, elapsed, None
    except Exception as exc:  # network failure counts as a failed sample
        elapsed = (time.perf_counter() - started) * 1000
        return 0, elapsed, f"{type(exc).__name__}: {exc}"


async def run(args: argparse.Namespace) -> dict[str, Any]:
    run_id = f"load-{uuid.uuid4().hex[:8]}"
    latencies: list[float] = []
    statuses: Counter[int] = Counter()
    errors: Counter[str] = Counter()
    queue: asyncio.Queue[int] = asyncio.Queue()
    for index in range(args.requests):
        queue.put_nowait(index)

    limits = httpx.Limits(
        max_connections=args.concurrency * 2,
        max_keepalive_connections=args.concurrency,
    )
    headers = {"X-API-Key": args.api_key} if args.api_key else {}

    async with httpx.AsyncClient(
        base_url=args.base_url.rstrip("/"),
        headers=headers,
        timeout=args.timeout,
        limits=limits,
    ) as client:

        async def worker() -> None:
            while True:
                try:
                    index = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                status, elapsed, error = await _request(client, args, run_id, index)
                latencies.append(elapsed)
                statuses[status] += 1
                if error:
                    errors[error] += 1

        started = time.perf_counter()
        await asyncio.gather(*[worker() for _ in range(args.concurrency)])
        wall_seconds = time.perf_counter() - started

    succeeded = sum(count for status, count in statuses.items() if 200 <= status < 300)
    return {
        "run_id": run_id,
        "base_url": args.base_url,
        "mode": args.mode,
        "requests": args.requests,
        "concurrency": args.concurrency,
        "wall_seconds": round(wall_seconds, 3),
        "throughput_rps": round(args.requests / wall_seconds, 2) if wall_seconds else 0.0,
        "succeeded": succeeded,
        "failed": args.requests - succeeded,
        "statuses": {str(status): count for status, count in sorted(statuses.items())},
        "errors": dict(errors),
        "latency_ms": {
            "min": round(min(latencies), 2) if latencies else 0.0,
            "p50": round(_percentile(latencies, 0.50), 2),
            "p95": round(_percentile(latencies, 0.95), 2),
            "p99": round(_percentile(latencies, 0.99), 2),
            "max": round(max(latencies), 2) if latencies else 0.0,
            "mean": round(statistics.fmean(latencies), 2) if latencies else 0.0,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--api-key", default=os.environ.get("AETHER_API_KEY", ""))
    parser.add_argument("--requests", type=int, default=1000)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--mode", choices=("ingest", "read", "mixed"), default="ingest")
    parser.add_argument("--read-limit", type=int, default=20)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--json", type=Path, help="write the result as JSON to this path")
    parser.add_argument(
        "--max-error-rate",
        type=float,
        default=0.0,
        help="fail when failed/requests exceeds this fraction (default: any failure)",
    )
    args = parser.parse_args()
    if args.concurrency < 1 or args.requests < 1:
        parser.error("--requests and --concurrency must be positive")

    result = asyncio.run(run(args))
    print(json.dumps(result, indent=2))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    error_rate = result["failed"] / result["requests"]
    return 0 if error_rate <= args.max_error_rate else 1


if __name__ == "__main__":
    raise SystemExit(main())
