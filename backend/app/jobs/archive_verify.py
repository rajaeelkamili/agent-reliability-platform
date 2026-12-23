"""Verify cold archive integrity.

Re-reads every archive object, compares size, SHA-256 and record counts with
its append-only manifest, and exits non-zero when any object is missing or
damaged. Run it on a schedule to catch bit rot or a botched storage move.

Examples::

    python -m app.jobs.archive_verify
    python -m app.jobs.archive_verify --tenant <id>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import uuid

from app.config import settings
from app.core.metrics import ARCHIVE_VERIFICATIONS
from app.db.session import SessionLocal
from app.services.archive import archive_store, verify_all_archives


async def _run(tenant_id: uuid.UUID | None) -> dict:
    if not settings.archive_enabled:
        return {"enabled": False, "reason": "ARCHIVE_ENABLED is false"}
    store = archive_store()
    if store is None:
        return {"enabled": False, "reason": "archive storage is not configured"}

    async with SessionLocal() as db:
        summary = await verify_all_archives(db, store, tenant_id=tenant_id)

    checked = int(summary["checked"])
    failed = int(summary["failed"])
    ARCHIVE_VERIFICATIONS.labels(outcome="ok").inc(checked - failed)
    ARCHIVE_VERIFICATIONS.labels(outcome="damaged").inc(failed)
    return {
        "enabled": True,
        "checked": checked,
        "failed": failed,
        "ok": summary["ok"],
        "failures": summary["failures"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify cold archive objects")
    parser.add_argument("--tenant", type=uuid.UUID, default=None)
    args = parser.parse_args()
    result = asyncio.run(_run(args.tenant))
    print(json.dumps(result, indent=2, default=str))
    if result.get("enabled") and not result.get("ok"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
