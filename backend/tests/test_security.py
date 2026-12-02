from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import select

from app.core.keys import generate_api_key
from app.db.session import SessionLocal
from app.models.tenancy import ApiKey, Project, Tenant


def test_cross_tenant_trace_is_not_visible(client, tenant_b):
    trace_id = str(uuid.uuid4())
    response = client.post(
        "/api/v1/ingest/traces",
        json={"traces": [{"id": trace_id, "agent_name": "secret-agent", "spans": []}]},
        headers={"Idempotency-Key": "cross-tenant-1"},
    )
    assert response.status_code == 202

    detail = client.get(f"/api/v1/traces/{trace_id}", headers=tenant_b)
    assert detail.status_code == 404

    listing = client.get("/api/v1/traces", headers=tenant_b)
    assert listing.status_code == 200
    ids = [item["id"] for item in listing.json()["items"]]
    assert trace_id not in ids


def test_unknown_key_is_rejected(client):
    response = client.post(
        "/api/v1/traces",
        json={"agent_name": "x"},
        headers={"X-API-Key": "definitely-not-a-key"},
    )
    assert response.status_code == 401


async def _mint_read_only_key() -> str:
    raw, prefix, digest = generate_api_key()
    async with SessionLocal() as session:
        tenant = (await session.execute(select(Tenant))).scalars().first()
        project = (
            (await session.execute(select(Project).where(Project.tenant_id == tenant.id)))
            .scalars()
            .first()
        )
        session.add(
            ApiKey(
                tenant_id=tenant.id,
                project_id=project.id,
                name="ro",
                key_prefix=prefix,
                key_hash=digest,
                scopes=["read"],
            )
        )
        await session.commit()
    return raw


def test_read_only_key_cannot_ingest(client):
    raw = asyncio.run(_mint_read_only_key())
    response = client.post(
        "/api/v1/ingest/traces",
        json={"traces": [{"agent_name": "x", "spans": []}]},
        headers={"X-API-Key": raw, "Idempotency-Key": "ro-1"},
    )
    assert response.status_code == 403


async def _mint_and_revoke_key() -> str:
    from datetime import UTC, datetime

    raw, prefix, digest = generate_api_key()
    async with SessionLocal() as session:
        tenant = (await session.execute(select(Tenant))).scalars().first()
        project = (
            (await session.execute(select(Project).where(Project.tenant_id == tenant.id)))
            .scalars()
            .first()
        )
        key = ApiKey(
            tenant_id=tenant.id,
            project_id=project.id,
            name="revoked",
            key_prefix=prefix,
            key_hash=digest,
            scopes=["read"],
        )
        session.add(key)
        await session.flush()
        key.revoked_at = datetime.now(UTC)
        await session.commit()
    return raw


def test_revoked_key_is_rejected(client):
    raw = asyncio.run(_mint_and_revoke_key())
    response = client.get("/api/v1/traces", headers={"X-API-Key": raw})
    assert response.status_code == 401


def test_idempotency_conflict_returns_409(client):
    payload = {"traces": [{"agent_name": "agent", "spans": []}]}
    first = client.post(
        "/api/v1/ingest/traces", json=payload, headers={"Idempotency-Key": "idem-sec"}
    )
    assert first.status_code == 202
    second = client.post(
        "/api/v1/ingest/traces",
        json={"traces": [{"agent_name": "different", "spans": []}]},
        headers={"Idempotency-Key": "idem-sec"},
    )
    assert second.status_code == 409
