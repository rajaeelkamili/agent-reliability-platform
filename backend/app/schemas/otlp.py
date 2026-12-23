from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class OtlpAnyValue(BaseModel):
    """OTLP JSON AnyValue. Only one field is set per value."""

    stringValue: str | None = None
    boolValue: bool | None = None
    intValue: int | str | None = None
    doubleValue: float | None = None
    arrayValue: dict[str, Any] | None = None
    kvlistValue: dict[str, Any] | None = None
    bytesValue: str | None = None


class OtlpKeyValue(BaseModel):
    key: str
    value: OtlpAnyValue | None = None


class OtlpStatus(BaseModel):
    code: int | str | None = None
    message: str | None = None


class OtlpSpan(BaseModel):
    traceId: str
    spanId: str
    parentSpanId: str | None = None
    name: str = "span"
    kind: int | str | None = None
    startTimeUnixNano: int | str | None = None
    endTimeUnixNano: int | str | None = None
    attributes: list[OtlpKeyValue] = Field(default_factory=list)
    status: OtlpStatus | None = None
    events: list[dict[str, Any]] = Field(default_factory=list)


class OtlpScopeSpans(BaseModel):
    scope: dict[str, Any] | None = None
    spans: list[OtlpSpan] = Field(default_factory=list)


class OtlpResource(BaseModel):
    attributes: list[OtlpKeyValue] = Field(default_factory=list)


class OtlpResourceSpans(BaseModel):
    resource: OtlpResource | None = None
    scopeSpans: list[OtlpScopeSpans] = Field(default_factory=list)


class OtlpExportRequest(BaseModel):
    resourceSpans: list[OtlpResourceSpans] = Field(default_factory=list)
