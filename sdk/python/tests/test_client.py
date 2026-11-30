from __future__ import annotations

import json

import httpx
import pytest

from aether_sdk import AetherClient, AetherError
from aether_sdk.redaction import redact


def _recording_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_trace_and_span_contexts_build_nested_payload():
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(202, json={"batch_id": "b1", "status": "accepted"})

    http = _recording_client(handler)
    client = AetherClient("http://aether.local", "key", http_client=http)
    with client.trace("support-agent", metadata={"env": "test"}):
        with client.span("retrieve", kind="retrieval") as outer:
            outer.set_output({"documents": 3})
            with client.span("call-model", kind="llm", model="gpt-4o-mini") as inner:
                inner.set_usage(tokens_input=10, tokens_output=5, cost_usd=0.001)
    client.flush()

    assert len(captured) == 1
    payload = captured[0]
    assert payload["traces"][0]["agent_name"] == "support-agent"
    assert payload["traces"][0]["status"] == "completed"
    spans = payload["traces"][0]["spans"]
    assert [span["name"] for span in spans] == ["retrieve", "call-model"]
    assert spans[0]["parent_span_id"] is None
    assert spans[1]["parent_span_id"] == spans[0]["id"]
    assert spans[1]["model"] == "gpt-4o-mini"
    assert spans[1]["tokens_input"] == 10
    assert spans[1]["latency_ms"] is not None


def test_failed_span_and_trace_are_marked_failed():
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(202, json={"batch_id": "b2", "status": "accepted"})

    client = AetherClient(
        "http://aether.local", http_client=_recording_client(handler)
    )
    with pytest.raises(RuntimeError):
        with client.trace("failing-agent"):
            with client.span("boom"):
                raise RuntimeError("provider exploded")
    client.flush()

    trace = captured[0]["traces"][0]
    assert trace["status"] == "failed"
    assert trace["spans"][0]["status"] == "error"
    assert "provider exploded" in trace["spans"][0]["error"]


def test_flush_sends_idempotency_key_and_auth_header():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(202, json={"batch_id": "b3", "status": "accepted"})

    client = AetherClient(
        "http://aether.local", "secret-key", http_client=_recording_client(handler)
    )
    with client.trace("agent"):
        pass
    client.flush()

    assert len(seen) == 1
    assert seen[0].headers["X-API-Key"] == "secret-key"
    assert seen[0].headers["Idempotency-Key"]


def test_retry_reuses_the_same_idempotency_key():
    keys: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        keys.append(request.headers["Idempotency-Key"])
        if len(keys) == 1:
            return httpx.Response(503, text="unavailable")
        return httpx.Response(202, json={"batch_id": "b4", "status": "accepted"})

    client = AetherClient(
        "http://aether.local",
        http_client=_recording_client(handler),
        max_retries=1,
        retry_backoff_seconds=0.0,
    )
    with client.trace("agent"):
        pass
    client.flush()

    assert len(keys) == 2
    assert keys[0] == keys[1]


def test_client_error_raises_without_retry():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(422, json={"detail": "invalid span"})

    client = AetherClient(
        "http://aether.local", http_client=_recording_client(handler)
    )
    with client.trace("agent"):
        pass
    with pytest.raises(AetherError) as excinfo:
        client.flush()

    assert excinfo.value.status_code == 422
    assert calls == 1


def test_buffer_flushes_at_batch_size():
    batches: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        batches.append([trace["agent_name"] for trace in payload["traces"]])
        return httpx.Response(202, json={"batch_id": "b5", "status": "accepted"})

    client = AetherClient(
        "http://aether.local",
        batch_size=2,
        http_client=_recording_client(handler),
    )
    for name in ("one", "two"):
        with client.trace(name):
            pass
    assert batches == [["one", "two"]]
    assert client.flush() == {}


def test_redaction_removes_secrets_and_truncates():
    value = {
        "api_key": "super-secret",
        "Authorization": "Bearer abc",
        "prompt": "x" * 50,
        "nested": {"password": "pw", "ok": 1},
    }
    cleaned = redact(value, max_chars=10)
    assert cleaned["api_key"] == "[REDACTED]"
    assert cleaned["Authorization"] == "[REDACTED]"
    assert cleaned["nested"]["password"] == "[REDACTED]"
    assert cleaned["nested"]["ok"] == 1
    assert cleaned["prompt"].startswith("x" * 10)
    assert "truncated 40 chars" in cleaned["prompt"]


def test_span_requires_active_trace():
    http = _recording_client(lambda request: httpx.Response(202))
    client = AetherClient("http://aether.local", http_client=http)
    with pytest.raises(RuntimeError, match="active trace"), client.span("orphan"):
        pass
