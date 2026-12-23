from __future__ import annotations

import base64

TRACE_HEX = "4bf92f3577b34da6a3ce929d0e0e4736"
ROOT_SPAN_HEX = "00f067aa0ba902b7"
CHILD_SPAN_HEX = "a1b2c3d4e5f60718"

START_NS = 1_700_000_000_000_000_000
END_NS = START_NS + 250_000_000


def _kv(key: str, value) -> dict:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    if isinstance(value, dict):
        return {
            "key": key,
            "value": {
                "kvlistValue": {
                    "values": [_kv(item_key, item) for item_key, item in value.items()]
                }
            },
        }
    return {"key": key, "value": {"stringValue": value}}


def _payload(spans: list[dict], resource: dict | None = None) -> dict:
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        _kv(key, value)
                        for key, value in (
                            resource or {"service.name": "checkout-agent"}
                        ).items()
                    ]
                },
                "scopeSpans": [{"scope": {"name": "aether.sdk"}, "spans": spans}],
            }
        ]
    }


def _root_span(**overrides) -> dict:
    span = {
        "traceId": TRACE_HEX,
        "spanId": ROOT_SPAN_HEX,
        "name": "invoke_agent checkout",
        "kind": 1,
        "startTimeUnixNano": str(START_NS),
        "endTimeUnixNano": str(START_NS + 100_000_000),
        "attributes": [
            _kv("gen_ai.request.model", "gpt-4o-mini"),
            _kv("gen_ai.usage.input_tokens", 100),
            _kv("gen_ai.usage.output_tokens", 50),
            _kv("aether.cost_usd", 0.0123),
            _kv("gen_ai.prompt", "hello"),
            _kv("gen_ai.completion", "world"),
        ],
        "status": {"code": 1},
    }
    span.update(overrides)
    return span


def _child_span(**overrides) -> dict:
    span = {
        "traceId": TRACE_HEX,
        "spanId": CHILD_SPAN_HEX,
        "parentSpanId": ROOT_SPAN_HEX,
        "name": "lookup_order",
        "kind": 3,
        "startTimeUnixNano": str(START_NS + 20_000_000),
        "endTimeUnixNano": str(END_NS),
        "attributes": [
            _kv("traceloop.span.kind", "tool"),
            _kv("aether.tool.name", "orders.lookup"),
        ],
        "status": {"code": 2, "message": "order service timeout"},
    }
    span.update(overrides)
    return span


def _only_trace(client) -> dict:
    listing = client.get("/api/v1/traces", params={"limit": 10})
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert len(items) == 1
    detail = client.get(f"/api/v1/traces/{items[0]['id']}")
    assert detail.status_code == 200
    return detail.json()


def test_otlp_export_ingests_spans_and_maps_attributes(client):
    response = client.post(
        "/api/v1/otlp/v1/traces",
        json=_payload([_root_span(), _child_span()]),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 200
    assert response.json() == {"partialSuccess": {}}

    trace = _only_trace(client)
    assert trace["otel_trace_id"] == TRACE_HEX
    assert trace["agent_name"] == "checkout-agent"
    assert trace["status"] == "failed"
    assert trace["is_complete"] is True
    assert trace["total_tokens"] == 150
    assert trace["total_cost_usd"] == 0.0123
    assert trace["metadata"]["otlp"] is True

    spans = {span["otel_span_id"]: span for span in trace["spans"]}
    assert set(spans) == {ROOT_SPAN_HEX, CHILD_SPAN_HEX}

    root = spans[ROOT_SPAN_HEX]
    assert root["kind"] == "llm"
    assert root["parent_span_id"] is None
    assert root["model"] == "gpt-4o-mini"
    assert root["tokens_input"] == 100
    assert root["tokens_output"] == 50
    assert root["input"] == {"value": "hello"}
    assert root["output"] == {"value": "world"}
    assert root["latency_ms"] == 100.0

    child = spans[CHILD_SPAN_HEX]
    assert child["kind"] == "tool"
    assert child["parent_span_id"] == root["id"]
    assert child["status"] == "error"
    assert child["error"] == "order service timeout"
    assert child["attributes"]["aether.tool.name"] == "orders.lookup"


def test_otlp_accepts_base64_ids(client):
    trace_bytes = bytes.fromhex(TRACE_HEX)
    span_bytes = bytes.fromhex(ROOT_SPAN_HEX)
    payload = _payload(
        [
            _root_span(
                traceId=base64.b64encode(trace_bytes).decode(),
                spanId=base64.b64encode(span_bytes).decode(),
                parentSpanId=base64.b64encode(b"\x00" * 8).decode(),
            )
        ]
    )

    response = client.post("/api/v1/otlp/v1/traces", json=payload)
    assert response.status_code == 200

    trace = _only_trace(client)
    assert trace["otel_trace_id"] == TRACE_HEX
    assert trace["spans"][0]["otel_span_id"] == ROOT_SPAN_HEX
    assert trace["spans"][0]["parent_span_id"] is None


def test_otlp_rejects_all_zero_trace_id(client):
    payload = _payload([_root_span(traceId="0" * 32)])

    response = client.post("/api/v1/otlp/v1/traces", json=payload)
    assert response.status_code == 400
    assert "valid spans" in response.json()["detail"]


def test_otlp_partial_success_reports_rejected_spans(client):
    payload = _payload([_root_span(), _child_span(traceId="0" * 32)])

    response = client.post("/api/v1/otlp/v1/traces", json=payload)
    assert response.status_code == 200
    partial = response.json()["partialSuccess"]
    assert partial["rejectedSpans"] == 1
    assert "zeroes" in partial["errorMessage"]
    assert len(_only_trace(client)["spans"]) == 1


def test_otlp_replay_is_idempotent(client):
    payload = _payload([_root_span(), _child_span()])

    first = client.post("/api/v1/otlp/v1/traces", json=payload)
    second = client.post("/api/v1/otlp/v1/traces", json=payload)
    assert first.status_code == 200
    assert second.status_code == 200

    trace = _only_trace(client)
    assert len(trace["spans"]) == 2
    assert trace["total_tokens"] == 150


def test_otlp_rejects_protobuf_content_type(client):
    response = client.post(
        "/api/v1/otlp/v1/traces",
        json=_payload([_root_span()]),
        headers={"Content-Type": "application/x-protobuf"},
    )
    assert response.status_code == 415


def test_otlp_rejects_malformed_json(client):
    response = client.post(
        "/api/v1/otlp/v1/traces",
        content=b"{not json",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400
    assert "malformed OTLP JSON" in response.json()["detail"]


def test_nested_attribute_values_are_converted():
    from app.schemas.otlp import OtlpAnyValue
    from app.services.otlp import _any_value_to_python

    value = OtlpAnyValue.model_validate(
        {
            "arrayValue": {
                "values": [{"stringValue": "a"}, _kv("k", {"n": 1, "ok": True})["value"]]
            }
        }
    )
    assert _any_value_to_python(value) == ["a", {"n": 1, "ok": True}]


def test_otlp_accepts_list_attributes_and_rejects_malformed_ones(client):
    def export(values: list) -> int:
        span = _root_span()
        span["attributes"].append(
            {"key": "gen_ai.response.finish_reasons", "value": {"arrayValue": {"values": values}}}
        )
        return client.post("/api/v1/otlp/v1/traces", json=_payload([span])).status_code

    assert export([{"stringValue": "stop"}]) == 200
    assert export([{"stringValue": {"not": "a string"}}]) == 400
