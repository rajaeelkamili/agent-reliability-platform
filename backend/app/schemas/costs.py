from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class CostRecommendationRead(BaseModel):
    id: uuid.UUID
    title: str
    description: str
    category: str
    estimated_savings_usd: float
    status: str
    evidence: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}
