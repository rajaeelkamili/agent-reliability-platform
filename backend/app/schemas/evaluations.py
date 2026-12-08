from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class EvalDatasetCreate(BaseModel):
    name: str
    description: str | None = None
    kind: str = "qa"


class EvalDatasetRead(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    kind: str
    version: int
    content_hash: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class EvalItemCreate(BaseModel):
    input: dict[str, Any]
    expected: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class DatasetVersionRead(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    version: int
    content_hash: str
    item_count: int
    created_by: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class EvalRunCreate(BaseModel):
    dataset_id: uuid.UUID
    dataset_version_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None
    evaluator: str = "contains"
    evaluator_version: int | None = None
    seed: int = 0
    temperature: float = 0.0
    config: dict[str, Any] = Field(default_factory=dict)


class EvalRunRead(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_version_id: uuid.UUID | None
    model_id: uuid.UUID | None
    evaluator_version_id: uuid.UUID | None
    dataset_hash: str | None
    status: str
    metrics: dict[str, Any]
    config: dict[str, Any]
    created_at: datetime
    completed_at: datetime | None

    model_config = {"from_attributes": True}


class EvaluatorCreate(BaseModel):
    name: str
    kind: str = "deterministic"
    description: str | None = None


class EvaluatorRead(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    description: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class EvaluatorVersionCreate(BaseModel):
    version: int = 1
    config: dict[str, Any] = Field(default_factory=dict)
    code_hash: str | None = None


class EvaluatorVersionRead(BaseModel):
    id: uuid.UUID
    evaluator_id: uuid.UUID
    version: int
    config: dict[str, Any]
    code_hash: str | None
    calibration: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class EvaluatorCalibrationRequest(BaseModel):
    dataset_id: uuid.UUID
    model_id: uuid.UUID | None = None
    # Only affects whether the sample size is sufficient; the decision threshold always
    # comes from the evaluator version config so calibration and runs agree.
    min_samples: int | None = Field(None, ge=1)


class EvaluatorCalibrationRead(BaseModel):
    calibrated: bool
    evaluator: str
    evaluator_version: int
    dataset_id: uuid.UUID
    dataset_hash: str | None
    dataset_version: int
    threshold: float
    min_samples: int
    samples: int
    scored: int
    skipped: int
    errors: int
    agreement: float
    precision: float
    recall: float
    f1: float
    confusion: dict[str, int]
    model: str
    simulation: bool
    calibrated_at: str


class EvalResultRead(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    item_id: uuid.UUID
    evaluator_version_id: uuid.UUID
    score: float
    passed: bool
    confidence: float | None
    error: str | None
    details: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class FailureRead(BaseModel):
    id: uuid.UUID
    trace_id: uuid.UUID | None
    span_id: uuid.UUID | None
    type: str
    severity: str
    description: str
    evidence: dict[str, Any]
    detected_at: datetime

    model_config = {"from_attributes": True}
