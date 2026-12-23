from __future__ import annotations

import json

import httpx
import pytest

from aether_sdk import AetherError, AsyncAetherClient


def _recording_client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_async_trace_and_span_contexts_build_nested_payload():
    captured: list[dict] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(202, json={"batch_id": "b1", "status": "accepted"})

    http = _recording_client(handler)
    async with AsyncAetherClient("http://aether.local", "key", http_client=http) as client:
        async with client.trace("support-agent", metadata={"env": "test"}):
            async with client.span("retrieve", kind="retrieval") as outer:
                outer.set_output({"documents": 3})
                async with client.span("call-model", kind="llm", model="gpt-4o-mini") as inner:
                    inner.set_usage(tokens_input=10, tokens_output=5, cost_usd=0.001)
        await client.flush()

    assert len(captured) == 1
    payload = captured[0]
    assert payload["traces"][0]["agent_name"] == "support-agent"
    assert payload["traces"][0]["status"] == "completed"
    spans = payload["traces"][0]["spans"]
    assert [span["name"] for span in spans] == ["retrieve", "call-model"]
    assert spans[0]["parent_span_id"] is None
    assert spans[1]["parent_span_id"] == spans[0]["id"]
    assert spans[1]["model"] == "gpt-4o-mini"


async def test_async_flush_retries_and_fail_fast():
    calls = {"n": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(500, json={"detail": "boom"})
        return httpx.Response(202, json={"ok": True})

    http = _recording_client(handler)
    client = AsyncAetherClient(
        "http://aether.local", "key", http_client=http, retry_backoff_seconds=0
    )
    async with client.trace("agent"):
        pass
    result = await client.flush()
    assert result == {"ok": True}
    assert calls["n"] == 2
    await client.close()

    # 4xx fail-fast
    async def handler4(request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"detail": "bad payload"})

    http2 = _recording_client(handler4)
    client2 = AsyncAetherClient("http://aether.local", "key", http_client=http2)
    async with client2.trace("agent"):
        pass
    with pytest.raises(AetherError) as exc:
        await client2.flush()
    assert exc.value.status_code == 422
    await client2.close()
