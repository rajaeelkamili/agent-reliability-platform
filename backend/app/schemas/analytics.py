from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class AnalyticsSummary(BaseModel):
    total_traces: int
    success_rate: float
    avg_latency_ms: float
    total_cost_usd: float
    total_tokens: int
    failure_counts: dict[str, int]
    model_usage: list[dict[str, Any]]
    latency_histogram: list[dict[str, Any]]
