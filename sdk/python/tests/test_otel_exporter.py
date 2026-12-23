from __future__ import annotations

import json

import httpx
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Status, StatusCode

from aether_sdk import AetherSpanExporter


def _finished_spans():
    memory = InMemorySpanExporter()
    provider = TracerProvider(resource=Resource.create({"service.name": "checkout-agent"}))
    provider.add_span_processor(SimpleSpanProcessor(memory))
    tracer = provider.get_tracer("aether.test", "1.2.3")
    with tracer.start_as_current_span("invoke_agent") as root:
        root.set_attribute("gen_ai.request.model", "gpt-4o-mini")
        root.set_attribute("gen_ai.usage.input_tokens", 10)
        root.set_attribute("gen_ai.usage.output_tokens", 4)
        root.set_attribute("aether.cost_usd", 0.002)
        with tracer.start_as_current_span("lookup_order") as child:
            child.set_attribute("traceloop.span.kind", "tool")
            child.set_attribute("gen_ai.prompt", "find order 42")
            child.set_status(Status(StatusCode.ERROR, "timeout"))
    provider.shutdown()
    return memory.get_finished_spans()


def test_exporter_posts_otlp_json_with_nested_spans():
    captured: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={"partialSuccess": {}})

    exporter = AetherSpanExporter(
        "http://aether.local/",
        "key",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    assert exporter.export(_finished_spans()) == SpanExportResult.SUCCESS

    assert len(captured) == 1
    url, payload = captured[0]
    assert url == "http://aether.local/api/v1/otlp/v1/traces"

    resource_spans = payload["resourceSpans"]
    assert len(resource_spans) == 1
    resource = resource_spans[0]["resource"]["attributes"]
    assert {"key": "service.name", "value": {"stringValue": "checkout-agent"}} in resource

    scope_spans = resource_spans[0]["scopeSpans"]
    assert scope_spans[0]["scope"] == {"name": "aether.test", "version": "1.2.3"}
    spans = scope_spans[0]["spans"]
    assert [span["name"] for span in spans] == ["invoke_agent", "lookup_order"]

    root, child = spans
    assert len(root["traceId"]) == 32
    assert len(root["spanId"]) == 16
    assert "parentSpanId" not in root
    assert child["parentSpanId"] == root["spanId"]
    assert root["status"]["code"] == 0
    assert child["status"]["code"] == 2
    assert child["status"]["message"] == "timeout"

    attributes = {item["key"]: item["value"] for item in root["attributes"]}
    assert attributes["gen_ai.request.model"] == {"stringValue": "gpt-4o-mini"}
    assert attributes["gen_ai.usage.input_tokens"] == {"intValue": "10"}
    assert attributes["aether.cost_usd"] == {"doubleValue": 0.002}


def test_exporter_accepts_full_endpoint_url():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json={})

    exporter = AetherSpanExporter(
        "http://collector/aether/v1/traces",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    assert exporter.export([]) == SpanExportResult.SUCCESS
    assert seen == []

    exporter.export(_finished_spans())
    assert seen == ["http://collector/aether/v1/traces"]


def test_exporter_reports_failure_on_server_error():
    exporter = AetherSpanExporter(
        "http://aether.local",
        client=httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(503, json={}))
        ),
    )
    assert exporter.export(_finished_spans()) == SpanExportResult.FAILURE
    assert exporter.export([]) == SpanExportResult.SUCCESS
    assert exporter.force_flush() is True


def test_exporter_reports_failure_on_transport_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("collector down", request=request)

    exporter = AetherSpanExporter(
        "http://aether.local", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    assert exporter.export(_finished_spans()) == SpanExportResult.FAILURE
