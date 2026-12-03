from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.db.session import SessionLocal
from app.models.trace import AgentTrace


async def _age_trace(trace_id: str, days: int) -> None:
    async with SessionLocal() as db:
        await db.execute(
            update(AgentTrace)
            .where(AgentTrace.id == trace_id)
            .values(started_at=datetime.now(UTC) - timedelta(days=days))
        )
        await db.commit()


async def _trace_count() -> int:
    async with SessionLocal() as db:
        return len((await db.execute(select(AgentTrace.id))).scalars().all())


def _create_trace(client, agent: str) -> str:
    response = client.post("/api/v1/traces", json={"agent_name": agent, "status": "completed"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_retention_purges_only_old_traces(client):
    old_id = _create_trace(client, "old-agent")
    recent_id = _create_trace(client, "recent-agent")
    asyncio.run(_age_trace(old_id, days=400))

    response = client.post("/api/v1/admin/retention/run", json={})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["dry_run"] is False
    assert body["purged"]["traces"] == 1

    assert client.get(f"/api/v1/traces/{old_id}").status_code == 404
    assert client.get(f"/api/v1/traces/{recent_id}").status_code == 200


def test_retention_dry_run_reports_without_deleting(client):
    old_id = _create_trace(client, "dry-run-agent")
    asyncio.run(_age_trace(old_id, days=400))

    response = client.post("/api/v1/admin/retention/run", json={"dry_run": True})
    assert response.status_code == 200
    body = response.json()
    assert body["dry_run"] is True
    assert body["purged"]["traces"] == 1

    assert client.get(f"/api/v1/traces/{old_id}").status_code == 200
    assert asyncio.run(_trace_count()) == 1


def test_retention_policy_is_reported(client):
    body = client.post("/api/v1/admin/retention/run", json={"dry_run": True}).json()
    assert body["policy"]["trace_days"] == 30
    assert body["policy"]["ingest_batch_days"] == 7
    assert set(body["purged"]) == {
        "failures",
        "traces",
        "eval_runs",
        "benchmark_runs",
        "routing_decisions",
        "ingest_batches",
        "cost_recommendations",
    }
