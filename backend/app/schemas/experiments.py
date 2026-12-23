from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ExperimentCreate(BaseModel):
    name: str
    description: str | None = None
    baseline_model_id: uuid.UUID
    candidate_model_id: uuid.UUID
    dataset_id: uuid.UUID
    mode: str = Field("canary", pattern="^(canary|shadow)$")
    traffic_percent: int = Field(10, ge=0, le=100)
    metric: str = Field("score_mean", pattern="^(score_mean|accuracy|latency_ms_p95)$")
    evaluator: str = Field(
        "contains",
        pattern="^(exact_match|contains|numeric|token_f1|judge|groundedness|retrieval|safety)$",
    )
    min_improvement: float = Field(0.0, ge=0.0)
    max_regression: float = Field(0.0, ge=0.0)
    trials: int = Field(1, ge=1)
    seed: int = Field(0, ge=0)
    temperature: float = Field(0.0, ge=0.0)


class ExperimentRead(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    description: str | None
    baseline_model_id: uuid.UUID | None
    candidate_model_id: uuid.UUID | None
    dataset_id: uuid.UUID | None
    mode: str
    traffic_percent: int
    metric: str
    evaluator: str
    min_improvement: float
    max_regression: float
    trials: int
    seed: int
    temperature: float
    status: str
    created_by: str | None
    approved_by: str | None
    approved_at: datetime | None
    evidence: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ExperimentEventRead(BaseModel):
    id: uuid.UUID
    experiment_id: uuid.UUID
    action: str
    actor: str
    note: str | None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ExperimentEventList(BaseModel):
    items: list[ExperimentEventRead]
    total: int


class ExperimentEvaluateRequest(BaseModel):
    note: str | None = None


class ExperimentTransitionRequest(BaseModel):
    note: str | None = None
