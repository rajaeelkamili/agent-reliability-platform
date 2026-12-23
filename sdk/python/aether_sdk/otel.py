from __future__ import annotations

import base64
from collections.abc import Sequence
from typing import Any

import httpx
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.trace import SpanKind, StatusCode

_OTLP_PATH = "/api/v1/otlp/v1/traces"

_KIND = {
    SpanKind.INTERNAL: 1,
    SpanKind.SERVER: 2,
    SpanKind.CLIENT: 3,
    SpanKind.PRODUCER: 4,
    SpanKind.CONSUMER: 5,
}

_STATUS = {
    StatusCode.UNSET: 0,
    StatusCode.OK: 1,
    StatusCode.ERROR: 2,
}


def _any_value(value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"boolValue": value}
    if isinstance(value, int):
        return {"intValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    if isinstance(value, str):
        return {"stringValue": value}
    if isinstance(value, (bytes, bytearray)):
        return {"bytesValue": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, (list, tuple)):
        return {"arrayValue": {"values": [_any_value(item) for item in value]}}
    if isinstance(value, dict):
        return {
            "kvlistValue": {
                "values": [
                    {"key": str(key), "value": _any_value(item)}
                    for key, item in value.items()
                ]
            }
        }
    return {"stringValue": str(value)}


def _attributes(attributes: Any) -> list[dict[str, Any]]:
    return [
        {"key": str(key), "value": _any_value(value)}
        for key, value in (attributes or {}).items()
    ]


def _scope(span: ReadableSpan) -> dict[str, Any]:
    scope = span.instrumentation_scope
    if scope is None:
        return {}
    result = {"name": scope.name}
    if scope.version:
        result["version"] = scope.version
    return result


def _span(span: ReadableSpan) -> dict[str, Any]:
    context = span.context
    parent = span.parent
    status = span.status
    payload: dict[str, Any] = {
        "traceId": f"{context.trace_id:032x}",
        "spanId": f"{context.span_id:016x}",
        "name": span.name,
        "kind": _KIND.get(span.kind, 1),
        "startTimeUnixNano": str(span.start_time),
        "attributes": _attributes(span.attributes),
        "status": {"code": _STATUS.get(status.status_code, 0)},
        "events": [
            {
                "name": event.name,
                "timeUnixNano": str(event.timestamp),
                "attributes": _attributes(event.attributes),
            }
            for event in span.events
        ],
    }
    if parent is not None:
        payload["parentSpanId"] = f"{parent.span_id:016x}"
    if span.end_time is not None:
        payload["endTimeUnixNano"] = str(span.end_time)
    if status.description:
        payload["status"]["message"] = status.description
    return payload


class AetherSpanExporter(SpanExporter):
    """OpenTelemetry span exporter that posts OTLP/HTTP JSON to AETHER.

    Use it with a standard `BatchSpanProcessor`; AETHER maps `gen_ai.*` and
    `llm.*` attributes onto spans, tokens, cost and model:

        exporter = AetherSpanExporter("http://localhost:8000", api_key="...")
        provider.add_span_processor(BatchSpanProcessor(exporter))

    Pass a full URL ending in `/v1/traces` to override the default path.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        *,
        timeout: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._endpoint = base_url if base_url.rstrip("/").endswith("/v1/traces") else (
            base_url.rstrip("/") + _OTLP_PATH
        )
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["X-API-Key"] = api_key
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout, headers=headers)

    def _payload(self, spans: Sequence[ReadableSpan]) -> dict[str, Any]:
        resources: dict[int, dict[str, Any]] = {}
        ordered = sorted(
            (span for span in spans if span.context is not None),
            key=lambda span: span.start_time or 0,
        )
        for span in ordered:
            resource = span.resource
            bucket = resources.setdefault(
                id(resource),
                {"resource": {"attributes": _attributes(resource.attributes)}, "scopes": {}},
            )
            scope = bucket["scopes"].setdefault(
                _scope_name(span), {"scope": _scope(span), "spans": []}
            )
            scope["spans"].append(_span(span))
        return {
            "resourceSpans": [
                {
                    "resource": bucket["resource"],
                    "scopeSpans": list(bucket["scopes"].values()),
                }
                for bucket in resources.values()
                if any(scope["spans"] for scope in bucket["scopes"].values())
            ]
        }

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        payload = self._payload(spans)
        if not payload["resourceSpans"]:
            return SpanExportResult.SUCCESS
        try:
            response = self._client.post(self._endpoint, json=payload)
        except httpx.HTTPError:
            return SpanExportResult.FAILURE
        if response.status_code >= 500:
            return SpanExportResult.FAILURE
        if response.status_code >= 400:
            return SpanExportResult.FAILURE
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        if self._owns_client:
            self._client.close()

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return True


def _scope_name(span: ReadableSpan) -> str:
    scope = span.instrumentation_scope
    if scope is None:
        return ""
    return f"{scope.name}@{scope.version or ''}"
