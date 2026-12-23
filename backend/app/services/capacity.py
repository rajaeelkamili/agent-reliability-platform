"""Measure the telemetry load against ADR 0001's columnar-store triggers.

The ADR deliberately gates ClickHouse (or an equivalent) on measured load, not
vendor benchmarks. This module turns observed counters into a decision record;
it never assumes a threshold was crossed because the deployment is large.
"""

from __future__ import annotations

from typing import Any

# Triggers copied from docs/adr/0001-telemetry-storage.md. Keep them in sync.
MIN_SUSTAINED_DAYS = 14
INGEST_SPANS_PER_SECOND = 2_000
P95_QUERY_MS = 2_000
TELEMETRY_BYTES = 500 * 1024**3


def evaluate_capacity(
    *,
    spans_per_second: float,
    observed_days: float,
    p95_query_ms: float,
    telemetry_bytes: int,
) -> dict[str, Any]:
    """Evaluate each trigger and return the evidence behind the decision.

    The ingest trigger requires two consecutive weeks of observation; a large
    spike over a short window is reported but does not count as sustained.
    """
    sustained = observed_days >= MIN_SUSTAINED_DAYS
    ingest_hit = sustained and spans_per_second >= INGEST_SPANS_PER_SECOND
    latency_hit = p95_query_ms >= P95_QUERY_MS
    size_hit = telemetry_bytes >= TELEMETRY_BYTES

    triggers: dict[str, dict[str, Any]] = {
        "ingest": {
            "hit": ingest_hit,
            "value_spans_per_second": round(spans_per_second, 3),
            "threshold": INGEST_SPANS_PER_SECOND,
            "observed_days": round(observed_days, 2),
            "requires_sustained_days": MIN_SUSTAINED_DAYS,
            "sustained": sustained,
        },
        "query_latency": {
            "hit": latency_hit,
            "value_p95_ms": round(p95_query_ms, 2),
            "threshold_ms": P95_QUERY_MS,
        },
        "table_size": {
            "hit": size_hit,
            "value_bytes": telemetry_bytes,
            "threshold_bytes": TELEMETRY_BYTES,
        },
        "downsampling": {
            "hit": False,
            "detail": "operator decision; not inferred from counters",
        },
    }
    return {
        "triggers": triggers,
        "adopt_columnar": any(item["hit"] for item in triggers.values()),
        "note": (
            "Any hit requires a published load test and two consecutive weeks of evidence "
            "(ADR 0001)."
        ),
    }
