from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Scope = Literal["ingest", "read", "admin"]


def _default_scopes() -> list[Scope]:
    return ["read"]


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    scopes: list[Scope] = Field(default_factory=_default_scopes, min_length=1)
    expires_in_days: int | None = Field(None, ge=1, le=3650)


class ApiKeyRead(BaseModel):
    id: uuid.UUID
    name: str
    key_prefix: str
    project_id: uuid.UUID | None
    scopes: list[str]
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None
    revoked_at: datetime | None
    status: str = "active"

    model_config = {"from_attributes": True}


class ApiKeyCreated(ApiKeyRead):
    """Returned once, at creation. The raw `key` is never stored or shown again."""

    key: str


class CurrentPrincipalRead(BaseModel):
    tenant_id: uuid.UUID
    tenant_name: str
    tenant_slug: str
    project_id: uuid.UUID | None
    project_name: str | None
    project_slug: str | None
    api_key_id: uuid.UUID | None
    scopes: list[str]
    is_bootstrap: bool
    auth_required: bool
