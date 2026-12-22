from __future__ import annotations

from app.services.capacity import evaluate_capacity


def test_below_thresholds_does_not_adopt_a_columnar_store():
    decision = evaluate_capacity(
        spans_per_second=120,
        observed_days=30,
        p95_query_ms=180,
        telemetry_bytes=40 * 1024**3,
    )

    assert decision["adopt_columnar"] is False
    assert decision["triggers"]["ingest"]["sustained"] is True
    assert decision["triggers"]["downsampling"]["hit"] is False


def test_ingest_trigger_needs_two_weeks_of_evidence():
    short = evaluate_capacity(
        spans_per_second=5_000,
        observed_days=3,
        p95_query_ms=100,
        telemetry_bytes=1024,
    )
    assert short["triggers"]["ingest"]["sustained"] is False
    assert short["triggers"]["ingest"]["hit"] is False

    sustained = evaluate_capacity(
        spans_per_second=5_000,
        observed_days=14,
        p95_query_ms=100,
        telemetry_bytes=1024,
    )
    assert sustained["triggers"]["ingest"]["hit"] is True
    assert sustained["adopt_columnar"] is True


def test_latency_and_size_triggers_stand_alone():
    latency = evaluate_capacity(
        spans_per_second=1,
        observed_days=1,
        p95_query_ms=2_500,
        telemetry_bytes=1,
    )
    assert latency["triggers"]["query_latency"]["hit"] is True
    assert latency["adopt_columnar"] is True

    size = evaluate_capacity(
        spans_per_second=1,
        observed_days=1,
        p95_query_ms=1,
        telemetry_bytes=501 * 1024**3,
    )
    assert size["triggers"]["table_size"]["hit"] is True
    assert size["adopt_columnar"] is True
