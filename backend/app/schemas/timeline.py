from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class TimelineSpan(BaseModel):
    id: uuid.UUID
    parent_span_id: uuid.UUID | None
    name: str
    kind: str
    status: str
    started_at: datetime
    ended_at: datetime | None
    latency_ms: float
    self_ms: float
    percent_of_trace: float
    depth: int
    on_critical_path: bool
    model: str | None
    tokens_input: int
    tokens_output: int
    cost_usd: float
    error: str | None


class CriticalPathStep(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    duration_ms: float
    self_ms: float


class TraceTimeline(BaseModel):
    trace_id: uuid.UUID
    wall_clock_ms: float
    is_complete: bool
    critical_path: list[CriticalPathStep]
    critical_path_ms: float
    spans: list[TimelineSpan]
    orphans: list[str]
    warnings: list[str]
    attribution: list[dict[str, Any]]
