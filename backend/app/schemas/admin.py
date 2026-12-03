from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class RetentionRunRequest(BaseModel):
    dry_run: bool = False


class RetentionRunResponse(BaseModel):
    dry_run: bool
    policy: dict[str, Any]
    purged: dict[str, int]
