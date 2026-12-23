"""Delete cold archive objects past the configured retention window.

Objects are kept forever unless ``ARCHIVE_RETENTION_DAYS`` is set. Each removal
appends a tombstone row, so the append-only manifest keeps describing what was
archived while the tombstone records the intentional deletion. Run it on a
schedule only after the archive retention window has been agreed with the
tenant.

Examples::

    python -m app.jobs.archive_expire
    python -m app.jobs.archive_expire --tenant <id> --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import json
import uuid

from app.config import settings
from app.db.session import SessionLocal
from app.services.archive import archive_store, expire_archives
from app.services.audit import Actor


async def _run(tenant_id: uuid.UUID | None, dry_run: bool) -> dict:
    if not settings.archive_enabled:
        return {"enabled": False, "reason": "ARCHIVE_ENABLED is false"}
    if settings.archive_retention_days <= 0:
        return {"enabled": False, "reason": "ARCHIVE_RETENTION_DAYS is not set"}
    store = archive_store()
    if store is None:
        return {"enabled": False, "reason": "archive storage is not configured"}

    async with SessionLocal() as db:
        return await expire_archives(
            db,
            store,
            older_than_days=settings.archive_retention_days,
            actor=Actor("system:archive-expiry-job"),
            tenant_id=tenant_id,
            dry_run=dry_run,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Expire cold archive objects")
    parser.add_argument("--tenant", type=uuid.UUID, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    result = asyncio.run(_run(args.tenant, args.dry_run))
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
