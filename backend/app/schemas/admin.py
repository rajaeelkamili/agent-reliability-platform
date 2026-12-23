from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.traces import SpanRead, TraceRead


class RetentionRunRequest(BaseModel):
    dry_run: bool = False


class RetentionPolicyUpdate(BaseModel):
    """Patch fields for a tenant retention policy.

    Omitted fields are left unchanged. Explicit `null` clears an override and
    inherits the global value. `0` keeps that table forever.
    """

    trace_days: int | None = Field(None, ge=0)
    failure_days: int | None = Field(None, ge=0)
    eval_run_days: int | None = Field(None, ge=0)
    benchmark_run_days: int | None = Field(None, ge=0)
    routing_decision_days: int | None = Field(None, ge=0)
    ingest_batch_days: int | None = Field(None, ge=0)
    cost_recommendation_days: int | None = Field(None, ge=0)
    legal_hold: bool | None = None
    legal_hold_reason: str | None = None


class RetentionPolicyResponse(BaseModel):
    global_policy: dict[str, int | None]
    override: dict[str, int | None]
    effective: dict[str, int | None]
    legal_hold: bool
    legal_hold_reason: str | None
    legal_hold_set_at: datetime | None
    legal_hold_set_by: str | None
    updated_at: datetime | None


class RetentionRunResponse(BaseModel):
    dry_run: bool
    policy: dict[str, Any]
    purged: dict[str, int]
    legal_hold: bool = False
    legal_hold_reason: str | None = None
    archive: dict[str, Any] | None = None


class ArchiveRead(BaseModel):
    id: uuid.UUID
    path: str
    format: str
    cutoff_at: datetime
    window_started_at: datetime | None
    window_ended_at: datetime | None
    trace_count: int
    span_count: int
    size_bytes: int
    sha256: str
    created_at: datetime
    expired_at: datetime | None = None

    model_config = {"from_attributes": True}


class ArchiveList(BaseModel):
    items: list[ArchiveRead]
    total: int
    limit: int
    offset: int


class ArchiveVerifyResponse(BaseModel):
    id: uuid.UUID
    ok: bool
    problems: list[str]
    path: str
    sha256_expected: str
    sha256_actual: str
    size_bytes_expected: int
    size_bytes_actual: int
    trace_count_expected: int
    trace_count_actual: int
    span_count_expected: int
    span_count_actual: int


class ArchivedTraceResponse(BaseModel):
    archive: ArchiveRead
    trace: TraceRead
    spans: list[SpanRead]
