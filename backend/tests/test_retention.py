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
    assert body["legal_hold"] is False
    assert set(body["purged"]) == {
        "failures",
        "traces",
        "eval_runs",
        "benchmark_runs",
        "routing_decisions",
        "ingest_batches",
        "cost_recommendations",
    }


def test_tenant_override_can_extend_and_shorten_the_window(client):
    old_id = _create_trace(client, "override-agent")
    asyncio.run(_age_trace(old_id, days=40))

    patched = client.patch("/api/v1/admin/retention", json={"trace_days": 60})
    assert patched.status_code == 200, patched.text
    assert patched.json()["override"]["trace_days"] == 60
    assert patched.json()["effective"]["trace_days"] == 60

    preview = client.post("/api/v1/admin/retention/run", json={"dry_run": True}).json()
    assert preview["policy"]["trace_days"] == 60
    assert preview["purged"]["traces"] == 0

    shortened = client.patch("/api/v1/admin/retention", json={"trace_days": 10})
    assert shortened.status_code == 200
    assert shortened.json()["effective"]["trace_days"] == 10

    purged = client.post("/api/v1/admin/retention/run", json={}).json()
    assert purged["policy"]["trace_days"] == 10
    assert purged["purged"]["traces"] == 1
    assert client.get(f"/api/v1/traces/{old_id}").status_code == 404


def test_zero_override_keeps_a_table_forever(client):
    old_id = _create_trace(client, "forever-agent")
    asyncio.run(_age_trace(old_id, days=400))

    patched = client.patch("/api/v1/admin/retention", json={"trace_days": 0})
    assert patched.status_code == 200
    assert patched.json()["override"]["trace_days"] == 0
    assert patched.json()["effective"]["trace_days"] is None

    purged = client.post("/api/v1/admin/retention/run", json={}).json()
    assert purged["purged"]["traces"] == 0
    assert client.get(f"/api/v1/traces/{old_id}").status_code == 200


def test_legal_hold_blocks_purging_until_released(client):
    old_id = _create_trace(client, "held-agent")
    asyncio.run(_age_trace(old_id, days=400))

    held = client.patch(
        "/api/v1/admin/retention",
        json={"legal_hold": True, "legal_hold_reason": "litigation hold"},
    )
    assert held.status_code == 200
    assert held.json()["legal_hold"] is True
    assert held.json()["legal_hold_reason"] == "litigation hold"
    assert held.json()["legal_hold_set_at"]

    blocked = client.post("/api/v1/admin/retention/run", json={}).json()
    assert blocked["legal_hold"] is True
    assert blocked["legal_hold_reason"] == "litigation hold"
    assert all(count == 0 for count in blocked["purged"].values())
    assert client.get(f"/api/v1/traces/{old_id}").status_code == 200

    released = client.patch("/api/v1/admin/retention", json={"legal_hold": False})
    assert released.status_code == 200
    assert released.json()["legal_hold"] is False
    assert released.json()["legal_hold_reason"] is None

    purged = client.post("/api/v1/admin/retention/run", json={}).json()
    assert purged["legal_hold"] is False
    assert purged["purged"]["traces"] == 1
    assert client.get(f"/api/v1/traces/{old_id}").status_code == 404


def test_patch_preserves_unmentioned_overrides_and_rejects_negative_days(client):
    client.patch("/api/v1/admin/retention", json={"trace_days": 45})
    patched = client.patch("/api/v1/admin/retention", json={"failure_days": 15})
    assert patched.status_code == 200
    assert patched.json()["override"]["trace_days"] == 45
    assert patched.json()["override"]["failure_days"] == 15

    invalid = client.patch("/api/v1/admin/retention", json={"trace_days": -1})
    assert invalid.status_code == 422


def test_retention_overrides_are_tenant_scoped(client, tenant_b):
    client.patch("/api/v1/admin/retention", json={"trace_days": 90})

    other = client.get("/api/v1/admin/retention", headers=tenant_b)
    assert other.status_code == 200, other.text
    body = other.json()
    assert body["override"]["trace_days"] is None
    assert body["effective"]["trace_days"] == 30
    assert body["legal_hold"] is False


def test_scheduled_job_reports_overrides_and_holds(client, monkeypatch):
    from app.config import settings as app_settings
    from app.jobs.retention import _run

    old_id = _create_trace(client, "scheduled-agent")
    asyncio.run(_age_trace(old_id, days=400))
    client.patch(
        "/api/v1/admin/retention",
        json={"trace_days": 0, "legal_hold": True, "legal_hold_reason": "hold"},
    )

    monkeypatch.setattr(app_settings, "retention_enabled", True)
    monkeypatch.setattr(app_settings, "retention_trace_days", 30)
    result = asyncio.run(_run(None, True))

    tenant_id = client.get("/api/v1/auth/me").json()["tenant_id"]
    entry = result["tenants"][tenant_id]
    assert entry["legal_hold"] is True
    assert entry["legal_hold_reason"] == "hold"
    assert entry["policy"]["trace_days"] is None
    assert entry["counts"]["traces"] == 0
    assert client.get(f"/api/v1/traces/{old_id}").status_code == 200
