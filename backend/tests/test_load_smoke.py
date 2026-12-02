from __future__ import annotations

import asyncio

import httpx
import pytest

from app.main import app


@pytest.mark.asyncio
async def test_concurrent_ingest_smoke():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        async def one(i: int):
            return await client.post(
                "/api/v1/ingest/traces",
                json={
                    "traces": [
                        {
                            "agent_name": f"load-agent-{i % 5}",
                            "spans": [{"name": "s", "kind": "chain"}],
                        }
                    ]
                },
                headers={"Idempotency-Key": f"load-{i}"},
            )

        results = await asyncio.gather(*[one(i) for i in range(40)])
    statuses = [r.status_code for r in results]
    assert all(s in (200, 202) for s in statuses), statuses[:5]
    assert len(statuses) == 40
