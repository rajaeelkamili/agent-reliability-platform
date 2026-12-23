from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.db.session import SessionLocal, set_tenant_context
from app.models.tenancy import Tenant
from app.models.trace import AgentTrace


async def _seed_two_tenants() -> tuple[str, str, str, str]:
    async with SessionLocal() as session:
        tenant_a = (
            await session.execute(select(Tenant).where(Tenant.slug == "default"))
        ).scalar_one()
        tenant_b = Tenant(name="RLS Tenant B", slug="rls-tenant-b")
        session.add(tenant_b)
        await session.flush()

        trace_a = AgentTrace(tenant_id=tenant_a.id, agent_name="agent-a")
        trace_b = AgentTrace(tenant_id=tenant_b.id, agent_name="agent-b")
        session.add_all([trace_a, trace_b])
        await session.commit()
        return str(tenant_a.id), str(tenant_b.id), str(trace_a.id), str(trace_b.id)


async def _visible_agents(tenant_id: str | None) -> list[str]:
    async with SessionLocal() as session:
        await session.execute(text("SET ROLE aether_app"))
        await set_tenant_context(session, None if tenant_id is None else uuid.UUID(tenant_id))
        rows = (await session.execute(select(AgentTrace.agent_name))).scalars().all()
        return list(rows)


def test_rls_filters_traces_to_the_session_tenant(client):
    tenant_a, tenant_b, trace_a, trace_b = asyncio.run(_seed_two_tenants())

    assert asyncio.run(_visible_agents(tenant_a)) == ["agent-a"]
    assert asyncio.run(_visible_agents(tenant_b)) == ["agent-b"]
    assert asyncio.run(_visible_agents(None)) == []

    # Application filters still work when a principal is set.
    assert client.get(f"/api/v1/traces/{trace_a}").status_code == 200


def test_rls_rejects_writes_for_another_tenant(client):
    tenant_a, tenant_b, _trace_a, _trace_b = asyncio.run(_seed_two_tenants())

    async def _insert_as_b() -> None:
        async with SessionLocal() as session:
            await session.execute(text("SET ROLE aether_app"))
            await set_tenant_context(session, uuid.UUID(tenant_b))
            session.add(AgentTrace(tenant_id=uuid.UUID(tenant_a), agent_name="smuggled"))
            await session.commit()

    with pytest.raises(DBAPIError):
        asyncio.run(_insert_as_b())
