from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class IngestSpan(BaseModel):
    id: uuid.UUID | None = None
    otel_span_id: str | None = None
    parent_span_id: uuid.UUID | None = None
    name: str
    kind: str | None = None
    status: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    latency_ms: float | None = None
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    tokens_input: int | None = None
    tokens_output: int | None = None
    cost_usd: float | None = None
    model: str | None = None


class IngestTrace(BaseModel):
    id: uuid.UUID | None = None
    otel_trace_id: str | None = None
    agent_name: str = "unknown"
    status: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    spans: list[IngestSpan] = Field(default_factory=list)


class IngestBatchRequest(BaseModel):
    traces: list[IngestTrace] = Field(default_factory=list)


class IngestTraceResult(BaseModel):
    trace_id: str
    status: str
    spans_created: int
    spans_updated: int


class IngestBatchResponse(BaseModel):
    batch_id: str
    status: str
    replay: bool
    traces: list[IngestTraceResult]
    spans_accepted: int
    spans_updated: int
    error: str | None = None
