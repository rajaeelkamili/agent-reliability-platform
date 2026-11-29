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
    created_at: datetime

    model_config = {"from_attributes": True}


class EvalItemCreate(BaseModel):
    input: dict[str, Any]
    expected: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvalRunCreate(BaseModel):
    dataset_id: uuid.UUID
    model_id: uuid.UUID | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class EvalRunRead(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    model_id: uuid.UUID | None
    status: str
    metrics: dict[str, Any]
    config: dict[str, Any]
    created_at: datetime
    completed_at: datetime | None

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
