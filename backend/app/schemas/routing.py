from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class RoutingRequest(BaseModel):
    task: str
    agent_name: str | None = None
    constraints: dict[str, Any] = Field(default_factory=dict)


class RoutingDecisionRead(BaseModel):
    id: uuid.UUID
    task: str
    constraints: dict[str, Any]
    chosen_model_id: uuid.UUID | None
    reason: str | None
    estimated_cost_usd: float | None
    estimated_latency_ms: float | None
    policy_version: str
    evidence: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}
