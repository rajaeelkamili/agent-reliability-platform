from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class LLMModelCreate(BaseModel):
    name: str
    provider: str
    model_id: str
    context_window: int = 8192
    cost_input_per_1k: float = 0.0
    cost_output_per_1k: float = 0.0
    supports_tools: bool = True
    supports_vision: bool = False
    active: bool = True
    tags: list[str] = Field(default_factory=list)


class LLMModelRead(BaseModel):
    id: uuid.UUID
    name: str
    provider: str
    model_id: str
    context_window: int
    cost_input_per_1k: float
    cost_output_per_1k: float
    supports_tools: bool
    supports_vision: bool
    active: bool
    tags: list[Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class BenchmarkRunCreate(BaseModel):
    name: str
    dataset: str
    config: dict[str, Any] = Field(default_factory=dict)


class BenchmarkRunRead(BaseModel):
    id: uuid.UUID
    name: str
    dataset: str
    dataset_hash: str | None
    status: str
    config: dict[str, Any]
    created_at: datetime
    completed_at: datetime | None

    model_config = {"from_attributes": True}


class BenchmarkResultRead(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    model_id: uuid.UUID
    accuracy: float | None
    score_mean: float | None
    score_ci95_low: float | None
    score_ci95_high: float | None
    latency_ms_p50: float | None
    latency_ms_p95: float | None
    latency_ms_p99: float | None
    tokens_total: int
    cost_usd: float
    samples: int
    trials: int
    errors: int
    simulation: bool
    details: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}
