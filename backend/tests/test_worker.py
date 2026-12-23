from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import select

from app.config import settings
from app.db.session import SessionLocal
from app.models.tenancy import Tenant
from app.services import ingestion
from app.workers import dispatch
from app.workers.queue import (
    JOB_BENCHMARK,
    JOB_EVALUATE,
    JOB_INGEST,
    OUTCOME_DEAD_LETTER,
    OUTCOME_RETRIED,
    Job,
    JobQueue,
)
from app.workers.runner import process_job


def _tenant_id() -> uuid.UUID:
    async def _load():
        async with SessionLocal() as db:
            return (await db.execute(select(Tenant.id))).scalars().first()

    return asyncio.run(_load())


def _process(kind: str, run_id: str) -> None:
    tenant_id = _tenant_id()

    async def _run():
        async with SessionLocal() as db:
            await process_job(db, kind, tenant_id, run_id)

    asyncio.run(_run())


def _dataset(client, name: str) -> str:
    created = client.post("/api/v1/evaluations/datasets", json={"name": name, "kind": "qa"})
    assert created.status_code == 201
    dataset_id = created.json()["id"]
    for prompt, answer in (("capital of france", "Paris"), ("capital of italy", "Rome")):
        item = client.post(
            f"/api/v1/evaluations/datasets/{dataset_id}/items",
            json={"input": {"prompt": prompt}, "expected": {"answer": answer}},
        )
        assert item.status_code == 201
    return dataset_id


def test_worker_processes_an_evaluation_job(client):
    dataset_id = _dataset(client, "worker-eval")
    created = client.post(
        "/api/v1/evaluations/runs", json={"dataset_id": dataset_id, "evaluator": "contains"}
    )
    assert created.status_code == 201
    run_id = created.json()["id"]

    _process(JOB_EVALUATE, run_id)

    run = client.get(f"/api/v1/evaluations/runs/{run_id}").json()
    assert run["status"] == "completed"
    assert run["metrics"]["samples"] == 2
    results = client.get(f"/api/v1/evaluations/runs/{run_id}/results").json()
    assert results["total"] == 2


def test_worker_processes_a_benchmark_job(client):
    dataset_id = _dataset(client, "worker-bench")
    model_id = client.get("/api/v1/models").json()["items"][0]["id"]
    created = client.post(
        "/api/v1/benchmarks/runs",
        json={
            "name": "worker-bench",
            "dataset": "worker-bench",
            "config": {"model_ids": [model_id], "evaluator": "contains", "trials": 1},
        },
    )
    assert created.status_code == 201
    run_id = created.json()["id"]

    _process(JOB_BENCHMARK, run_id)

    runs = client.get("/api/v1/benchmarks/runs").json()["items"]
    run = next(item for item in runs if item["id"] == run_id)
    assert run["status"] == "completed"
    results = client.get(f"/api/v1/benchmarks/runs/{run_id}/results").json()
    assert len(results) == 1
    assert results[0]["samples"] == 2
    assert dataset_id  # dataset was used by name, id kept for clarity


def test_async_execution_queues_instead_of_running(client, monkeypatch):
    dataset_id = _dataset(client, "queued-eval")
    created = client.post(
        "/api/v1/evaluations/runs", json={"dataset_id": dataset_id, "evaluator": "contains"}
    )
    run_id = created.json()["id"]

    calls: list[tuple[str, str, str]] = []

    async def fake_enqueue(kind, tenant_id, run):
        calls.append((kind, str(tenant_id), str(run)))
        return "1-0"

    monkeypatch.setattr(dispatch, "enqueue_run", fake_enqueue)
    monkeypatch.setattr(settings, "async_execution", True)

    response = client.post(f"/api/v1/evaluations/runs/{run_id}/execute")
    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert calls == [(JOB_EVALUATE, str(_tenant_id()), run_id)]


def test_job_fields_round_trip():
    job = Job(
        kind=JOB_BENCHMARK,
        tenant_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        attempts=2,
    )
    assert Job.from_fields(job.fields()) == job


def test_async_ingestion_queues_and_the_worker_applies_the_batch(client, monkeypatch):
    monkeypatch.setattr(settings, "async_ingestion", True)
    calls: list[tuple[str, str]] = []

    async def fake_enqueue(tenant_id, batch_id):
        calls.append((str(tenant_id), str(batch_id)))
        return "1-0"

    monkeypatch.setattr(dispatch, "enqueue_ingest", fake_enqueue)

    trace_id = str(uuid.uuid4())
    payload = {
        "traces": [
            {"id": trace_id, "agent_name": "async-agent", "status": "completed", "spans": []}
        ]
    }
    headers = {"Idempotency-Key": "async-batch"}

    created = client.post("/api/v1/ingest/traces", json=payload, headers=headers)
    assert created.status_code == 202
    body = created.json()
    assert body["status"] == "queued"
    assert body["replay"] is False
    assert body["traces"] == []
    assert calls == [(str(_tenant_id()), body["batch_id"])]

    # Replaying the same key while queued returns the queue state, no second job.
    replay = client.post("/api/v1/ingest/traces", json=payload, headers=headers)
    assert replay.status_code == 202
    assert replay.json()["status"] == "queued"
    assert replay.json()["replay"] is True
    assert replay.json()["batch_id"] == body["batch_id"]
    assert len(calls) == 1

    _process(JOB_INGEST, body["batch_id"])

    status_response = client.get(f"/api/v1/ingest/batches/{body['batch_id']}")
    assert status_response.status_code == 200
    completed = status_response.json()
    assert completed["status"] == "completed"
    assert completed["traces"][0]["trace_id"] == trace_id
    assert client.get(f"/api/v1/traces/{trace_id}").status_code == 200


def test_failed_ingest_batch_records_the_error(client, monkeypatch):
    monkeypatch.setattr(settings, "async_ingestion", True)

    async def fake_enqueue(tenant_id, batch_id):
        return "1-0"

    async def boom(*args, **kwargs):
        raise RuntimeError("payload exploded")

    monkeypatch.setattr(dispatch, "enqueue_ingest", fake_enqueue)
    monkeypatch.setattr(ingestion, "_upsert_trace", boom)

    created = client.post(
        "/api/v1/ingest/traces",
        json={"traces": [{"agent_name": "broken"}]},
        headers={"Idempotency-Key": "async-broken"},
    )
    batch_id = created.json()["batch_id"]

    with pytest.raises(RuntimeError, match="payload exploded"):
        _process(JOB_INGEST, batch_id)

    failed = client.get(f"/api/v1/ingest/batches/{batch_id}").json()
    assert failed["status"] == "failed"
    assert "payload exploded" in failed["error"]

    # A failed key cannot be silently replayed with the same payload.
    retry = client.post(
        "/api/v1/ingest/traces",
        json={"traces": [{"agent_name": "broken"}]},
        headers={"Idempotency-Key": "async-broken"},
    )
    assert retry.status_code == 409
    assert "failed" in retry.json()["detail"]


class FakeRedis:
    def __init__(self) -> None:
        self.added: list[tuple[str, dict[str, str]]] = []
        self.acked: list[str] = []

    async def xadd(self, stream: str, fields: dict[str, str], **kwargs):
        self.added.append((stream, dict(fields)))
        return "2-0"

    async def xack(self, stream: str, group: str, entry_id: str) -> None:
        self.acked.append(entry_id)


def _failure_fields() -> dict[str, str]:
    return {
        "job_id": str(uuid.uuid4()),
        "kind": JOB_INGEST,
        "tenant_id": str(uuid.uuid4()),
        "run_id": str(uuid.uuid4()),
        "attempts": "0",
    }


def test_queue_retries_a_failed_job_and_acks_the_original():
    redis = FakeRedis()
    queue = JobQueue(redis, stream="jobs", group="g", consumer="c", dead_letter_stream="dlq")

    outcome = asyncio.run(
        queue.fail(
            "1-0",
            _failure_fields(),
            error="transient",
            max_attempts=3,
            backoff_ms=0,
        )
    )

    assert outcome == OUTCOME_RETRIED
    assert redis.acked == ["1-0"]
    stream, fields = redis.added[0]
    assert stream == "jobs"
    assert fields["attempts"] == "1"
    assert "error" not in fields


def test_queue_dead_letters_after_the_last_attempt():
    redis = FakeRedis()
    queue = JobQueue(redis, stream="jobs", group="g", consumer="c", dead_letter_stream="dlq")
    fields = _failure_fields()
    fields["attempts"] = "2"

    outcome = asyncio.run(
        queue.fail("1-0", fields, error="permanent", max_attempts=3, backoff_ms=0)
    )

    assert outcome == OUTCOME_DEAD_LETTER
    assert redis.acked == ["1-0"]
    stream, dead = redis.added[0]
    assert stream == "dlq"
    assert dead["attempts"] == "3"
    assert dead["error"] == "permanent"
