"""Run scheduled retention.

Examples::

    python -m app.jobs.retention              # purge every tenant with the configured policy
    python -m app.jobs.retention --dry-run    # count only
    python -m app.jobs.retention --tenant <id>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import uuid

from app.config import settings
from app.db.session import SessionLocal
from app.services.archive import archive_store
from app.services.audit import Actor
from app.services.retention import (
    policy_from_settings,
    purge_all_tenants,
    purge_tenant_effective,
)


async def _run(tenant_id: uuid.UUID | None, dry_run: bool) -> dict:
    policy = policy_from_settings(settings)
    if not settings.retention_enabled or not policy.enabled:
        return {"enabled": False, "policy": policy.as_dict()}
    store = archive_store()
    async with SessionLocal() as db:
        if tenant_id is not None:
            result = await purge_tenant_effective(
                db,
                tenant_id,
                policy,
                dry_run=dry_run,
                audit_actor=Actor("system:retention-job"),
                archive_store=store,
            )
            return {"enabled": True, "dry_run": dry_run, "tenants": {str(tenant_id): result}}
        tenants = await purge_all_tenants(
            db, policy, dry_run=dry_run, archive_store=store
        )
        return {
            "enabled": True,
            "dry_run": dry_run,
            "archive": store is not None,
            "tenants": tenants,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Purge telemetry beyond the retention window")
    parser.add_argument("--tenant", type=uuid.UUID, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    print(json.dumps(asyncio.run(_run(args.tenant, args.dry_run)), indent=2))


if __name__ == "__main__":
    main()
