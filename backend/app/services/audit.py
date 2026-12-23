"""Append-only audit trail for control-plane changes.

Events are written in the caller's transaction so a mutation and its audit row
commit together. Runtime database credentials can only INSERT and SELECT on
`audit_events` (enforced by the migration), which keeps history immutable even if
application code regresses.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tenancy import AuditEvent


@dataclass(frozen=True, slots=True)
class Actor:
    label: str
    api_key_id: uuid.UUID | None = None


def actor_from(principal: Any) -> Actor:
    """Describe the caller without exposing key material."""
    key_id = getattr(principal, "api_key_id", None)
    if key_id is None:
        label = "bootstrap" if getattr(principal, "is_bootstrap", False) else "system"
        return Actor(label)
    return Actor(f"api_key:{key_id}", key_id)


async def record(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor: Actor,
    action: str,
    resource_type: str,
    resource_id: str | uuid.UUID | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    """Add an audit row to the current transaction; the caller commits."""
    event = AuditEvent(
        tenant_id=tenant_id,
        actor=actor.label,
        actor_key_id=actor.api_key_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        metadata_=metadata or {},
    )
    db.add(event)
    await db.flush()
    return event
