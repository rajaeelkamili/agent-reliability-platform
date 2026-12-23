from __future__ import annotations

import base64
import binascii
import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import ensure_utc
from app.schemas.ingest import (
    IngestBatchRequest,
    IngestBatchResponse,
    IngestSpan,
    IngestTrace,
)
from app.schemas.otlp import OtlpAnyValue, OtlpExportRequest, OtlpKeyValue, OtlpSpan
from app.services.ingestion import ingest_batch

_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "aether.otlp.v1")

_KIND_NAMES = {
    0: "unspecified",
    1: "internal",
    2: "server",
    3: "client",
    4: "producer",
    5: "consumer",
}

_INPUT_KEYS = ("gen_ai.input.messages", "gen_ai.prompt", "llm.prompts", "input.value")
_OUTPUT_KEYS = ("gen_ai.output.messages", "gen_ai.completion", "llm.completions", "output.value")
_MODEL_KEYS = (
    "gen_ai.request.model",
    "gen_ai.response.model",
    "llm.request.model",
    "llm.response.model",
    "llm.model_name",
    "model",
)
_INPUT_TOKEN_KEYS = (
    "gen_ai.usage.input_tokens",
    "gen_ai.usage.prompt_tokens",
    "llm.usage.prompt_tokens",
    "llm.token_count.prompt",
)
_OUTPUT_TOKEN_KEYS = (
    "gen_ai.usage.output_tokens",
    "gen_ai.usage.completion_tokens",
    "llm.usage.completion_tokens",
    "llm.token_count.completion",
)
_COST_KEYS = (
    "aether.cost_usd",
    "gen_ai.usage.cost_usd",
    "gen_ai.usage.total_cost",
    "llm.usage.total_cost",
)


class InvalidOtlpPayload(ValueError):
    pass


def _stable(*parts: str | uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, ":".join(str(part) for part in parts))


def _normalize_hex_id(raw: str, *, expected_bytes: int) -> str:
    value = raw.strip()
    if not value:
        raise ValueError("span or trace id is empty")
    compact = value.lower()
    if len(compact) == expected_bytes * 2:
        try:
            int(compact, 16)
        except ValueError:
            pass
        else:
            if int(compact, 16) == 0:
                raise ValueError("span or trace id must not be all zeroes")
            return compact
    try:
        decoded = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("span or trace id is neither hexadecimal nor base64") from exc
    if len(decoded) != expected_bytes:
        raise ValueError(
            f"span or trace id decodes to {len(decoded)} bytes, expected {expected_bytes}"
        )
    if not any(decoded):
        raise ValueError("span or trace id must not be all zeroes")
    return decoded.hex()


def normalize_trace_id(raw: str) -> str:
    return _normalize_hex_id(raw, expected_bytes=16)


def normalize_span_id(raw: str) -> str | None:
    compact = raw.strip()
    if not compact:
        return None
    # An all-zero span id is the OTLP sentinel for "no parent".
    if len(compact) == 16 and compact.lower() == "0" * 16:
        return None
    try:
        decoded = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError):
        decoded = b""
    if len(decoded) == 8 and not any(decoded):
        return None
    return _normalize_hex_id(raw, expected_bytes=8)


def _any_value_to_python(value: OtlpAnyValue | dict[str, Any] | None) -> Any:
    if value is None:
        return None
    if isinstance(value, dict):
        # Values nested in arrayValue/kvlistValue arrive as plain JSON objects.
        try:
            value = OtlpAnyValue.model_validate(value)
        except ValidationError as exc:
            raise InvalidOtlpPayload("invalid nested attribute value") from exc
    if value.stringValue is not None:
        return value.stringValue
    if value.boolValue is not None:
        return value.boolValue
    if value.intValue is not None:
        try:
            return int(value.intValue)
        except (TypeError, ValueError):
            return value.intValue
    if value.doubleValue is not None:
        return value.doubleValue
    if value.arrayValue is not None:
        return [
            _any_value_to_python(item)
            for item in value.arrayValue.get("values", [])
            if isinstance(item, dict) or item is None
        ]
    if value.kvlistValue is not None:
        return {
            item.get("key"): _any_value_to_python(item.get("value"))
            for item in value.kvlistValue.get("values", [])
            if isinstance(item, dict) and item.get("key") is not None
        }
    if value.bytesValue is not None:
        return value.bytesValue
    return None


def _attributes_to_dict(attributes: list[OtlpKeyValue]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for attribute in attributes:
        result[attribute.key] = _any_value_to_python(attribute.value)
    return result


def _timestamp(value: int | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str) and ("-" in value or "T" in value):
        try:
            return ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
        except ValueError:
            return None
    try:
        nanoseconds = int(value)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(nanoseconds / 1_000_000_000, tz=UTC)


def _first_float(attributes: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for key in keys:
        value = attributes.get(key)
        if value is None:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _first_int(attributes: dict[str, Any], keys: tuple[str, ...]) -> int | None:
    value = _first_float(attributes, keys)
    return int(value) if value is not None else None


def _first_str(attributes: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = attributes.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _payload(attributes: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any] | None:
    for key in keys:
        if key in attributes:
            value = attributes[key]
            return value if isinstance(value, dict) else {"value": value}
    return None


def _span_kind(attributes: dict[str, Any], otlp_kind: int | str | None) -> str:
    hint = attributes.get("traceloop.span.kind") or attributes.get("openinference.span.kind")
    if isinstance(hint, str) and hint:
        return hint.lower()
    if any(key.startswith(("gen_ai.", "llm.")) for key in attributes):
        return "llm"
    if isinstance(otlp_kind, int) and otlp_kind in _KIND_NAMES:
        return _KIND_NAMES[otlp_kind]
    if isinstance(otlp_kind, str):
        return otlp_kind.lower()
    return "chain"


def _status_code(value: int | str | None) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        normalized = value.strip().upper()
        if normalized in {"STATUS_CODE_ERROR", "ERROR"}:
            return 2
        if normalized in {"STATUS_CODE_OK", "OK"}:
            return 1
    return 0


def _to_ingest_span(tenant_id: uuid.UUID, trace_key: str, span: OtlpSpan) -> IngestSpan:
    attributes = _attributes_to_dict(span.attributes)
    span_key = normalize_span_id(span.spanId)
    if span_key is None:
        raise ValueError("span id must not be all zeroes")
    parent_key = normalize_span_id(span.parentSpanId) if span.parentSpanId else None
    started_at = _timestamp(span.startTimeUnixNano)
    ended_at = _timestamp(span.endTimeUnixNano)
    latency_ms = None
    if started_at is not None and ended_at is not None:
        latency_ms = (ended_at - started_at).total_seconds() * 1000
    status_code = _status_code(span.status.code if span.status is not None else None)
    error = None
    if status_code == 2:
        message = span.status.message if span.status is not None else None
        error = message or "span reported error"
    return IngestSpan(
        id=_stable("span", tenant_id, trace_key, span_key),
        otel_span_id=span_key,
        parent_span_id=_stable("span", tenant_id, trace_key, parent_key) if parent_key else None,
        name=span.name or "span",
        kind=_span_kind(attributes, span.kind),
        status="error" if status_code == 2 else "ok",
        started_at=started_at,
        ended_at=ended_at,
        latency_ms=latency_ms,
        input=_payload(attributes, _INPUT_KEYS),
        output=_payload(attributes, _OUTPUT_KEYS),
        attributes=attributes,
        error=error,
        tokens_input=_first_int(attributes, _INPUT_TOKEN_KEYS),
        tokens_output=_first_int(attributes, _OUTPUT_TOKEN_KEYS),
        cost_usd=_first_float(attributes, _COST_KEYS),
        model=_first_str(attributes, _MODEL_KEYS),
    )


def _trace_status(spans: list[IngestSpan]) -> tuple[str, datetime | None]:
    ends = [span.ended_at for span in spans if span.ended_at is not None]
    if any(span.status == "error" for span in spans):
        return "failed", max(ends) if ends else None
    if all(span.ended_at is not None for span in spans):
        return "completed", max(ends) if ends else None
    return "running", None


def convert_otlp(payload: OtlpExportRequest, tenant_id: uuid.UUID) -> tuple[
    IngestBatchRequest, int, str | None
]:
    grouped: dict[str, dict[str, Any]] = {}
    rejected = 0
    error_message: str | None = None
    for resource_span in payload.resourceSpans:
        resource_attributes = _attributes_to_dict(
            resource_span.resource.attributes if resource_span.resource is not None else []
        )
        agent_name = str(
            resource_attributes.get("gen_ai.agent.name")
            or resource_attributes.get("aether.agent.name")
            or resource_attributes.get("service.name")
            or "unknown"
        )
        for scope_span in resource_span.scopeSpans:
            scope = scope_span.scope or {}
            for otlp_span in scope_span.spans:
                try:
                    trace_key = normalize_trace_id(otlp_span.traceId)
                    converted = _to_ingest_span(tenant_id, trace_key, otlp_span)
                except ValueError as exc:
                    rejected += 1
                    error_message = str(exc)
                    continue
                bucket = grouped.setdefault(
                    trace_key,
                    {
                        "agent_name": agent_name,
                        "resource": resource_attributes,
                        "scope": scope,
                        "spans": [],
                    },
                )
                bucket["spans"].append(converted)

    traces: list[IngestTrace] = []
    for trace_key, bucket in grouped.items():
        spans: list[IngestSpan] = sorted(
            bucket["spans"],
            key=lambda span: (
                span.started_at or datetime.max.replace(tzinfo=UTC),
                str(span.id),
            ),
        )
        starts = [span.started_at for span in spans if span.started_at is not None]
        status, ended_at = _trace_status(spans)
        metadata: dict[str, Any] = {"otlp": True, "resource": bucket["resource"]}
        if bucket["scope"]:
            metadata["scope"] = bucket["scope"]
        traces.append(
            IngestTrace(
                id=_stable("trace", tenant_id, trace_key),
                otel_trace_id=trace_key,
                agent_name=bucket["agent_name"],
                status=status,
                started_at=min(starts) if starts else None,
                ended_at=ended_at,
                metadata=metadata,
                spans=spans,
            )
        )
    return IngestBatchRequest(traces=traces), rejected, error_message


def _idempotency_key(batch: IngestBatchRequest) -> str:
    digest = hashlib.sha256(batch.model_dump_json().encode("utf-8")).hexdigest()
    return f"otlp:{digest[:80]}"


async def ingest_otlp(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID | None,
    payload: OtlpExportRequest,
) -> tuple[IngestBatchResponse, int, str | None, bool]:
    batch, rejected, error_message = convert_otlp(payload, tenant_id)
    if not batch.traces:
        raise InvalidOtlpPayload("payload does not contain any valid spans")
    response, replay = await ingest_batch(
        db, tenant_id, project_id, _idempotency_key(batch), batch
    )
    return response, rejected, error_message, replay
