from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class SpanCreate(BaseModel):
    id: uuid.UUID | None = None
    trace_id: uuid.UUID
    otel_span_id: str | None = None
    parent_span_id: uuid.UUID | None = None
    name: str
    kind: str = "chain"
    status: str = "ok"
    started_at: datetime | None = None
    ended_at: datetime | None = None
    latency_ms: float | None = None
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    tokens_input: int = 0
    tokens_output: int = 0
    cost_usd: float = 0.0
    model: str | None = None


class SpanRead(BaseModel):
    id: uuid.UUID
    trace_id: uuid.UUID
    otel_span_id: str | None
    parent_span_id: uuid.UUID | None
    name: str
    kind: str
    status: str
    started_at: datetime
    ended_at: datetime | None
    latency_ms: float | None
    input: dict[str, Any] | None
    output: dict[str, Any] | None
    attributes: dict[str, Any]
    error: str | None
    tokens_input: int
    tokens_output: int
    cost_usd: float
    model: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class TraceCreate(BaseModel):
    id: uuid.UUID | None = None
    otel_trace_id: str | None = None
    agent_name: str
    status: str = "running"
    started_at: datetime | None = None
    ended_at: datetime | None = None
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    metadata: dict[str, Any] = Field(default_factory=dict)


class TraceRead(BaseModel):
    id: uuid.UUID
    otel_trace_id: str | None
    agent_name: str
    status: str
    started_at: datetime
    ended_at: datetime | None
    is_complete: bool
    total_tokens: int
    total_cost_usd: float
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias="metadata_",
        serialization_alias="metadata",
    )
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True, "populate_by_name": True}


class TraceDetail(TraceRead):
    spans: list[SpanRead] = Field(default_factory=list)


class TraceUpdate(BaseModel):
    status: str | None = None
    ended_at: datetime | None = None
    total_tokens: int | None = None
    total_cost_usd: float | None = None
    metadata: dict[str, Any] | None = None
