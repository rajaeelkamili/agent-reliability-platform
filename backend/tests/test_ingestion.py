from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta


def _batch(trace_id: uuid.UUID, spans: list[dict], **trace_fields) -> dict:
    trace = {"id": str(trace_id), "agent_name": "ingest-agent", **trace_fields, "spans": spans}
    return {"traces": [trace]}


def test_batch_ingest_creates_trace_and_spans(client):
    trace_id = uuid.uuid4()
    payload = _batch(
        trace_id,
        [
            {
                "id": str(uuid.uuid4()),
                "name": "plan",
                "kind": "chain",
                "tokens_input": 10,
                "tokens_output": 5,
                "cost_usd": 0.01,
            }
        ],
    )

    response = client.post(
        "/api/v1/ingest/traces", json=payload, headers={"Idempotency-Key": "batch-1"}
    )
    assert response.status_code == 202
    body = response.json()
    assert body["replay"] is False
    assert body["spans_accepted"] == 1
    assert body["traces"][0]["trace_id"] == str(trace_id)

    detail = client.get(f"/api/v1/traces/{trace_id}")
    assert detail.status_code == 200
    assert len(detail.json()["spans"]) == 1
    assert detail.json()["total_tokens"] == 15


def test_replaying_a_batch_is_idempotent(client):
    trace_id = uuid.uuid4()
    payload = _batch(trace_id, [{"id": str(uuid.uuid4()), "name": "plan"}])
    headers = {"Idempotency-Key": "batch-replay"}

    first = client.post("/api/v1/ingest/traces", json=payload, headers=headers)
    second = client.post("/api/v1/ingest/traces", json=payload, headers=headers)

    assert first.status_code == 202
    assert second.status_code == 202
    assert second.json()["replay"] is True
    assert second.json()["spans_accepted"] == first.json()["spans_accepted"]

    detail = client.get(f"/api/v1/traces/{trace_id}")
    assert len(detail.json()["spans"]) == 1


def test_reusing_an_idempotency_key_with_another_payload_is_rejected(client):
    headers = {"Idempotency-Key": "batch-conflict"}
    first = _batch(uuid.uuid4(), [{"name": "a"}])
    second = _batch(uuid.uuid4(), [{"name": "b"}])

    assert client.post("/api/v1/ingest/traces", json=first, headers=headers).status_code == 202
    conflict = client.post("/api/v1/ingest/traces", json=second, headers=headers)
    assert conflict.status_code == 409
    assert "Idempotency-Key" in conflict.json()["detail"]


def test_span_can_arrive_before_its_parent(client):
    trace_id = uuid.uuid4()
    child_id = uuid.uuid4()
    parent_id = uuid.uuid4()
    payload = _batch(
        trace_id,
        [
            {"id": str(child_id), "parent_span_id": str(parent_id), "name": "child"},
            {"id": str(parent_id), "name": "parent"},
        ],
    )

    response = client.post(
        "/api/v1/ingest/traces", json=payload, headers={"Idempotency-Key": "batch-order"}
    )
    assert response.status_code == 202
    assert response.json()["spans_accepted"] == 2

    timeline = client.get(f"/api/v1/traces/{trace_id}/timeline")
    assert timeline.status_code == 200
    assert timeline.json()["orphans"] == []


def test_timeline_reports_critical_path_and_self_time(client):
    trace_id = uuid.uuid4()
    root_id = uuid.uuid4()
    child_id = uuid.uuid4()
    start = datetime(2026, 1, 1, tzinfo=UTC)
    payload = _batch(
        trace_id,
        [
            {
                "id": str(child_id),
                "parent_span_id": str(root_id),
                "name": "child",
                "started_at": (start + timedelta(milliseconds=10)).isoformat(),
                "ended_at": (start + timedelta(milliseconds=70)).isoformat(),
            },
            {
                "id": str(root_id),
                "name": "root",
                "started_at": start.isoformat(),
                "ended_at": (start + timedelta(milliseconds=100)).isoformat(),
            },
        ],
        started_at=start.isoformat(),
        ended_at=(start + timedelta(milliseconds=100)).isoformat(),
        status="completed",
    )

    assert (
        client.post(
            "/api/v1/ingest/traces", json=payload, headers={"Idempotency-Key": "batch-timeline"}
        ).status_code
        == 202
    )

    timeline = client.get(f"/api/v1/traces/{trace_id}/timeline")
    assert timeline.status_code == 200
    body = timeline.json()
    assert body["is_complete"] is True
    assert body["wall_clock_ms"] == 100.0
    assert [step["name"] for step in body["critical_path"]] == ["root", "child"]
    assert body["critical_path_ms"] == 100.0

    by_name = {span["name"]: span for span in body["spans"]}
    assert by_name["root"]["self_ms"] == 40.0
    assert by_name["child"]["self_ms"] == 60.0
    assert by_name["child"]["depth"] == 1


def test_naive_timestamps_are_treated_as_utc(client):
    trace_id = uuid.uuid4()
    payload = _batch(
        trace_id,
        [
            {
                "name": "root",
                "started_at": "2026-01-01T00:00:00",
                "ended_at": "2026-01-01T00:00:01",
            }
        ],
        started_at="2026-01-01T00:00:00",
        ended_at="2026-01-01T00:00:01",
        status="completed",
    )

    response = client.post(
        "/api/v1/ingest/traces", json=payload, headers={"Idempotency-Key": "batch-naive"}
    )
    assert response.status_code == 202
    timeline = client.get(f"/api/v1/traces/{trace_id}/timeline").json()
    assert timeline["wall_clock_ms"] == 1000.0
    assert timeline["is_complete"] is True


def test_incomplete_trace_and_orphan_are_flagged(client):
    trace_id = uuid.uuid4()
    payload = _batch(
        trace_id,
        [
            {
                "id": str(uuid.uuid4()),
                "parent_span_id": str(uuid.uuid4()),
                "name": "orphan",
            }
        ],
    )

    assert (
        client.post(
            "/api/v1/ingest/traces", json=payload, headers={"Idempotency-Key": "batch-partial"}
        ).status_code
        == 202
    )

    detail = client.get(f"/api/v1/traces/{trace_id}")
    assert detail.json()["is_complete"] is False

    timeline = client.get(f"/api/v1/traces/{trace_id}/timeline").json()
    assert timeline["is_complete"] is False
    assert timeline["orphans"]
    assert any("incomplete" in warning.lower() for warning in timeline["warnings"])
    assert any("missing parent" in warning.lower() for warning in timeline["warnings"])
