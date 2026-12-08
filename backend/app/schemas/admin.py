from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class RetentionRunRequest(BaseModel):
    dry_run: bool = False


class RetentionPolicyUpdate(BaseModel):
    """Patch fields for a tenant retention policy.

    Omitted fields are left unchanged. Explicit `null` clears an override and
    inherits the global value. `0` keeps that table forever.
    """

    trace_days: int | None = Field(None, ge=0)
    failure_days: int | None = Field(None, ge=0)
    eval_run_days: int | None = Field(None, ge=0)
    benchmark_run_days: int | None = Field(None, ge=0)
    routing_decision_days: int | None = Field(None, ge=0)
    ingest_batch_days: int | None = Field(None, ge=0)
    cost_recommendation_days: int | None = Field(None, ge=0)
    legal_hold: bool | None = None
    legal_hold_reason: str | None = None


class RetentionPolicyResponse(BaseModel):
    global_policy: dict[str, int | None]
    override: dict[str, int | None]
    effective: dict[str, int | None]
    legal_hold: bool
    legal_hold_reason: str | None
    legal_hold_set_at: datetime | None
    legal_hold_set_by: str | None
    updated_at: datetime | None


class RetentionRunResponse(BaseModel):
    dry_run: bool
    policy: dict[str, Any]
    purged: dict[str, int]
    legal_hold: bool = False
    legal_hold_reason: str | None = None
