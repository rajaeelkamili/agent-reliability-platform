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
