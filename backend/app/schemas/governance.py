from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class SLOCreate(BaseModel):
    name: str
    agent_name: str | None = None
    objective: float = Field(0.99, gt=0.0, le=1.0)
    window_days: int = Field(7, ge=1, le=90)
    latency_target_ms: float | None = Field(None, gt=0.0)
    error_rate_target: float | None = Field(None, ge=0.0, le=1.0)


class SLORead(BaseModel):
    id: uuid.UUID
    name: str
    agent_name: str | None
    objective: float
    window_days: int
    latency_target_ms: float | None
    error_rate_target: float | None
    created_at: datetime

    model_config = {"from_attributes": True}


class SLOStatus(BaseModel):
    slo_id: str
    name: str
    agent_name: str | None
    objective: float
    window_days: int
    window_start: str
    status: str
    meets_objective: bool
    success_rate: float | None
    error_rate: float | None
    latency_p95_ms: float
    burn_rate: float | None
    breaches: list[str]
    evidence: dict[str, Any]


class BudgetCreate(BaseModel):
    name: str
    agent_name: str | None = None
    project_id: uuid.UUID | None = None
    period: str = Field("monthly", pattern="^(daily|weekly|monthly)$")
    limit_usd: float = Field(..., gt=0.0)
    alert_threshold: float = Field(0.8, ge=0.0, le=1.0)
    hard_stop: bool = False


class BudgetRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID | None
    agent_name: str | None
    name: str
    period: str
    limit_usd: float
    alert_threshold: float
    hard_stop: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class BudgetStatus(BaseModel):
    budget_id: str
    name: str
    agent_name: str | None
    period: str
    period_start: str
    limit_usd: float
    spend_usd: float
    remaining_usd: float
    utilization: float
    alert_threshold: float
    hard_stop: bool
    status: str
