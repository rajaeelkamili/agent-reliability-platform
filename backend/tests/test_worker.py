from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import select

from app.config import settings
from app.db.session import SessionLocal
from app.models.tenancy import Tenant
from app.workers import dispatch
from app.workers.queue import JOB_BENCHMARK, JOB_EVALUATE, Job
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
    )
    assert Job.from_fields(job.fields()) == job
