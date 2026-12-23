from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AnalyticsSummary(BaseModel):
    total_traces: int
    completed_traces: int
    failed_traces: int
    running_traces: int
    success_rate: float
    error_rate: float
    avg_latency_ms: float
    total_cost_usd: float
    total_tokens: int
    failure_counts: dict[str, int]
    model_usage: list[dict[str, Any]]
    latency_histogram: list[dict[str, Any]]


class WindowStats(BaseModel):
    traces: int
    completed: int
    failed: int
    success_rate: float | None
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    cost_usd: float
    tokens: int


class OverviewBucket(BaseModel):
    start: datetime
    completed: int
    failed: int
    latency_p95_ms: float | None
    cost_usd: float


class AgentHealth(BaseModel):
    agent_name: str
    traces: int
    failed: int
    success_rate: float | None
    previous_success_rate: float | None
    latency_p95_ms: float | None
    last_failed_trace_id: uuid.UUID | None
    last_failed_at: datetime | None


class OverviewModel(BaseModel):
    model: str
    calls: int
    cost_usd: float


class Overview(BaseModel):
    window_hours: int
    bucket_hours: int
    start: datetime
    end: datetime
    current: WindowStats
    previous: WindowStats
    series: list[OverviewBucket]
    agents: list[AgentHealth]
    failure_counts: dict[str, int]
    models: list[OverviewModel]


class RCAHypothesis(BaseModel):
    id: str
    title: str
    category: str
    confidence: str
    score: float
    evidence: dict[str, Any]
    caveat: str


class RCAReport(BaseModel):
    scope: str
    trace_id: uuid.UUID | None
    window_hours: int | None
    generated_at: datetime
    baseline: dict[str, Any]
    hypotheses: list[RCAHypothesis]
    evidence: dict[str, Any]


class NetworkStop(BaseModel):
    """One step of an agent. `stopped` counts the failed runs that ended here."""

    name: str
    runs: int
    stopped: int
    latency_p95_ms: float | None
    last_stopped_trace_id: uuid.UUID | None
    runs_by_bucket: list[int]
    stopped_by_bucket: list[int]


class NetworkLine(BaseModel):
    agent_name: str
    runs: int
    failed: int
    # Failed runs whose failing step was not recorded or is not shown.
    unlocated: int
    hidden_stops: int
    stops: list[NetworkStop]
    runs_by_bucket: list[int]
    failed_by_bucket: list[int]


class Network(BaseModel):
    start: datetime
    end: datetime
    bucket_hours: int
    lines: list[NetworkLine]


class RunRow(BaseModel):
    id: uuid.UUID
    agent_name: str
    status: str
    started_at: datetime
    duration_ms: float | None
    cost_usd: float
    # Step where a failed run stopped, when it was recorded.
    stopped_at: str | None
