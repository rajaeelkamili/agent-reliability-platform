"""Cold telemetry archive: write expired traces and spans to compressed objects.

Retention does not delete history silently. When archive storage is configured,
expired traces are serialized to newline-delimited JSON (gzip) before they are
removed from the hot tables, and one append-only manifest row records the
object path, checksum, size and counts. If the archive write fails the purge is
rolled back, so data is never lost because cold storage was unavailable.

The storage interface is intentionally small (`put_file`/`read`) so an
S3/MinIO implementation or a columnar writer can replace the local store
without touching the retention flow.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import tempfile
import uuid
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.db.session import set_tenant_context
from app.models.archive import ArchiveExpiration, TelemetryArchive, TelemetryArchiveTrace
from app.models.tenancy import TenantRetentionPolicy
from app.models.trace import AgentTrace, Span
from app.services.audit import Actor, record

TRACE_FIELDS = (
    "id",
    "tenant_id",
    "project_id",
    "otel_trace_id",
    "agent_name",
    "status",
    "started_at",
    "ended_at",
    "is_complete",
    "total_tokens",
    "total_cost_usd",
    "created_at",
    "updated_at",
)

SPAN_FIELDS = (
    "id",
    "tenant_id",
    "trace_id",
    "otel_span_id",
    "parent_span_id",
    "name",
    "kind",
    "status",
    "started_at",
    "ended_at",
    "latency_ms",
    "input",
    "output",
    "attributes",
    "error",
    "tokens_input",
    "tokens_output",
    "cost_usd",
    "model",
    "created_at",
    "updated_at",
)

BATCH_SIZE = 500


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    raise TypeError(f"cannot archive {type(value)!r}")


def _line(kind: str, record: dict[str, Any]) -> bytes:
    payload = json.dumps(
        {"type": kind, "record": record},
        default=_json_default,
        separators=(",", ":"),
        sort_keys=True,
    )
    return payload.encode("utf-8") + b"\n"


def _record(model: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    return {field: getattr(model, field) for field in fields}


@dataclass(frozen=True)
class StoredObject:
    path: str
    size_bytes: int
    sha256: str


class ArchiveStore(Protocol):
    def put_file(self, object_name: str, source: Path) -> StoredObject: ...

    def read(self, object_name: str) -> bytes: ...

    def delete(self, object_name: str) -> None: ...


class ArchiveUnavailable(RuntimeError):
    """The manifest exists but its object cannot be read or parsed."""


class ArchiveExpired(RuntimeError):
    """The object was intentionally removed by the archive-expiry policy."""


def _object_parts(object_name: str) -> tuple[str, ...]:
    """Validate a tenant-relative object name and split it into parts."""
    name = PurePosixPath(object_name)
    if name.is_absolute() or not name.parts or ".." in name.parts:
        raise ValueError(f"invalid archive object name: {object_name!r}")
    return name.parts


class LocalArchiveStore:
    """Writes archive objects under a directory, atomically.

    The directory is expected to be a mounted volume in Compose. Object names
    are tenant-scoped relative paths; absolute paths and `..` are rejected.
    """

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def _target(self, object_name: str) -> Path:
        target = (self.root / Path(*_object_parts(object_name))).resolve()
        if target != self.root and self.root not in target.parents:
            raise ValueError(f"archive object escapes the root: {object_name!r}")
        return target

    def put_file(self, object_name: str, source: Path) -> StoredObject:
        target = self._target(object_name)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, target)
        digest = hashlib.sha256()
        size = 0
        with target.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
                size += len(chunk)
        return StoredObject(path=object_name, size_bytes=size, sha256=digest.hexdigest())

    def read(self, object_name: str) -> bytes:
        return self._target(object_name).read_bytes()

    def delete(self, object_name: str) -> None:
        self._target(object_name).unlink(missing_ok=True)


class S3ArchiveStore:
    """Archive objects in S3-compatible storage (AWS S3, MinIO, R2).

    `boto3` is an optional dependency (`pip install 'aether-platform[s3]'`).
    Credentials come from the standard AWS chain (environment, shared profile,
    instance role); `ARCHIVE_S3_ENDPOINT_URL` points at MinIO or another
    compatible service. Object paths stay tenant-relative in manifests; the
    bucket and prefix are deployment configuration, not part of the record.
    """

    def __init__(
        self,
        bucket: str,
        *,
        prefix: str = "",
        endpoint_url: str | None = None,
        region: str = "us-east-1",
    ) -> None:
        try:
            import boto3
            from botocore.config import Config
        except ImportError as exc:  # pragma: no cover - depends on install extras
            raise RuntimeError(
                "the s3 archive backend requires boto3: pip install '.[s3]'"
            ) from exc
        if not bucket:
            raise RuntimeError("ARCHIVE_S3_BUCKET is required for the s3 backend")
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url or None,
            region_name=region or None,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )

    def _key(self, object_name: str) -> str:
        parts = _object_parts(object_name)
        return "/".join((self.prefix, *parts)) if self.prefix else "/".join(parts)

    def put_file(self, object_name: str, source: Path) -> StoredObject:
        key = self._key(object_name)
        digest = hashlib.sha256()
        size = 0
        with source.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
                size += len(chunk)
        self.client.upload_file(str(source), self.bucket, key)
        return StoredObject(path=object_name, size_bytes=size, sha256=digest.hexdigest())

    def read(self, object_name: str) -> bytes:
        from botocore.exceptions import ClientError

        key = self._key(object_name)
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code in {"NoSuchKey", "404", "NotFound"}:
                raise FileNotFoundError(key) from exc
            raise OSError(f"S3 read failed: {code or 'unknown'}") from exc
        return response["Body"].read()

    def delete(self, object_name: str) -> None:
        from botocore.exceptions import ClientError

        key = self._key(object_name)
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code in {"NoSuchKey", "404", "NotFound"}:
                return
            raise OSError(f"S3 delete failed: {code or 'unknown'}") from exc


def archive_store() -> ArchiveStore | None:
    """The configured store, or None when archiving is disabled."""
    if not settings.archive_enabled:
        return None
    backend = (settings.archive_backend or "local").strip().lower()
    if backend == "local":
        return LocalArchiveStore(settings.archive_dir)
    if backend == "s3":
        return S3ArchiveStore(
            settings.archive_s3_bucket,
            prefix=settings.archive_s3_prefix,
            endpoint_url=settings.archive_s3_endpoint_url or None,
            region=settings.archive_s3_region,
        )
    raise RuntimeError(f"unknown ARCHIVE_BACKEND: {settings.archive_backend!r}")


@dataclass(frozen=True)
class ArchiveResult:
    id: uuid.UUID | None
    path: str
    trace_count: int
    span_count: int
    size_bytes: int
    sha256: str | None
    window_started_at: datetime | None
    window_ended_at: datetime | None
    dry_run: bool

    def summary(self) -> dict[str, Any]:
        return {
            "id": str(self.id) if self.id else None,
            "path": self.path,
            "trace_count": self.trace_count,
            "span_count": self.span_count,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "window_started_at": self.window_started_at,
            "window_ended_at": self.window_ended_at,
        }


async def _counts(
    db: AsyncSession, tenant_id: uuid.UUID, cutoff: datetime
) -> tuple[int, int]:
    traces = int(
        await db.scalar(
            select(func.count())
            .select_from(AgentTrace)
            .where(AgentTrace.tenant_id == tenant_id, AgentTrace.started_at < cutoff)
        )
        or 0
    )
    spans = int(
        await db.scalar(
            select(func.count())
            .select_from(Span)
            .join(AgentTrace, Span.trace_id == AgentTrace.id)
            .where(AgentTrace.tenant_id == tenant_id, AgentTrace.started_at < cutoff)
        )
        or 0
    )
    return traces, spans


async def archive_tenant(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    cutoff: datetime,
    store: ArchiveStore,
    *,
    dry_run: bool = False,
) -> ArchiveResult | None:
    """Serialize traces older than `cutoff` and record a manifest.

    Rows are not deleted here; the caller owns the transaction and removes them
    after this succeeds. Returns None when there is nothing to archive.
    """
    await set_tenant_context(db, tenant_id)
    if dry_run:
        traces, spans = await _counts(db, tenant_id, cutoff)
        if not traces:
            return None
        return ArchiveResult(
            id=None,
            path="",
            trace_count=traces,
            span_count=spans,
            size_bytes=0,
            sha256=None,
            window_started_at=None,
            window_ended_at=None,
            dry_run=True,
        )

    trace_ids = list(
        (
            await db.execute(
                select(AgentTrace.id)
                .where(AgentTrace.tenant_id == tenant_id, AgentTrace.started_at < cutoff)
                .order_by(AgentTrace.started_at, AgentTrace.id)
            )
        )
        .scalars()
        .all()
    )
    if not trace_ids:
        return None

    archive_id = uuid.uuid4()
    created = datetime.now(cutoff.tzinfo) if cutoff.tzinfo else datetime.now(UTC)
    object_name = f"{tenant_id}/dt={created:%Y-%m}/{archive_id}.ndjson.gz"

    trace_count = 0
    span_count = 0
    window_start: datetime | None = None
    window_end: datetime | None = None
    entries: list[dict[str, Any]] = []

    tmp = tempfile.NamedTemporaryFile(
        delete=False, suffix=".ndjson.gz", prefix="aether-archive-"
    )
    try:
        with gzip.GzipFile(fileobj=tmp, mode="wb", mtime=0) as gz:
            for start in range(0, len(trace_ids), BATCH_SIZE):
                batch = trace_ids[start : start + BATCH_SIZE]
                rows = (
                    (
                        await db.execute(
                            select(AgentTrace)
                            .where(
                                AgentTrace.tenant_id == tenant_id,
                                AgentTrace.id.in_(batch),
                            )
                            .options(selectinload(AgentTrace.spans))
                            .order_by(AgentTrace.started_at, AgentTrace.id)
                        )
                    )
                    .scalars()
                    .all()
                )
                for trace in rows:
                    record = _record(trace, TRACE_FIELDS)
                    record["metadata"] = trace.metadata_
                    gz.write(_line("trace", record))
                    if window_start is None or trace.started_at < window_start:
                        window_start = trace.started_at
                    if window_end is None or trace.started_at > window_end:
                        window_end = trace.started_at
                    trace_count += 1
                    entries.append(
                        {
                            "archive_id": archive_id,
                            "trace_id": trace.id,
                            "tenant_id": tenant_id,
                            "started_at": trace.started_at,
                        }
                    )
                    for span in trace.spans:
                        gz.write(_line("span", _record(span, SPAN_FIELDS)))
                        span_count += 1
        # Windows refuses to replace a file that is still open.
        tmp.close()
        stored = store.put_file(object_name, Path(tmp.name))
    except BaseException:
        tmp.close()
        Path(tmp.name).unlink(missing_ok=True)
        raise

    row = TelemetryArchive(
        id=archive_id,
        tenant_id=tenant_id,
        path=stored.path,
        format="ndjson.gz",
        cutoff_at=cutoff,
        window_started_at=window_start,
        window_ended_at=window_end,
        trace_count=trace_count,
        span_count=span_count,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
    )
    db.add(row)
    await db.flush()
    for start in range(0, len(entries), BATCH_SIZE):
        await db.execute(
            insert(TelemetryArchiveTrace), entries[start : start + BATCH_SIZE]
        )

    return ArchiveResult(
        id=archive_id,
        path=stored.path,
        trace_count=trace_count,
        span_count=span_count,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        window_started_at=window_start,
        window_ended_at=window_end,
        dry_run=False,
    )


def _read_lines(data: bytes) -> list[dict[str, Any]]:
    text = gzip.decompress(data).decode("utf-8")
    records: list[dict[str, Any]] = []
    for line in text.splitlines():
        if not line:
            continue
        item = json.loads(line)
        if (
            not isinstance(item, dict)
            or item.get("type") not in {"trace", "span"}
            or not isinstance(item.get("record"), dict)
        ):
            raise ValueError("malformed archive record")
        records.append(item)
    return records


async def get_archive(
    db: AsyncSession, tenant_id: uuid.UUID, archive_id: uuid.UUID
) -> TelemetryArchive | None:
    return (
        await db.execute(
            select(TelemetryArchive).where(
                TelemetryArchive.id == archive_id,
                TelemetryArchive.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()


async def expiration_for(
    db: AsyncSession, tenant_id: uuid.UUID, archive_id: uuid.UUID
) -> datetime | None:
    return await db.scalar(
        select(ArchiveExpiration.expired_at).where(
            ArchiveExpiration.tenant_id == tenant_id,
            ArchiveExpiration.archive_id == archive_id,
        )
    )


async def find_archived_trace(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    trace_id: uuid.UUID,
    store: ArchiveStore,
) -> tuple[TelemetryArchive, dict[str, Any], list[dict[str, Any]]] | None:
    """Resolve a trace id to its archive and extract the trace plus its spans.

    The index row identifies one object; the object is read and scanned. A
    missing index row or a record absent from the object returns None. Storage
    errors propagate so the caller can report degraded cold storage.
    """
    archive_id = await db.scalar(
        select(TelemetryArchiveTrace.archive_id).where(
            TelemetryArchiveTrace.tenant_id == tenant_id,
            TelemetryArchiveTrace.trace_id == trace_id,
        )
    )
    if archive_id is None:
        return None
    row = await get_archive(db, tenant_id, archive_id)
    if row is None:
        return None
    if await expiration_for(db, tenant_id, archive_id) is not None:
        raise ArchiveExpired("archive object expired")

    target = str(trace_id)
    try:
        records = _read_lines(store.read(row.path))
    except (OSError, ValueError, EOFError, zlib.error) as exc:
        raise ArchiveUnavailable("archive object unavailable") from exc
    trace = next(
        (
            item["record"]
            for item in records
            if item["type"] == "trace" and item["record"]["id"] == target
        ),
        None,
    )
    if trace is None:
        return None
    spans = [
        item["record"]
        for item in records
        if item["type"] == "span" and item["record"]["trace_id"] == target
    ]
    return row, trace, spans


async def list_archives(
    db: AsyncSession, tenant_id: uuid.UUID, limit: int, offset: int
) -> tuple[list[tuple[TelemetryArchive, datetime | None]], int]:
    total = int(
        await db.scalar(
            select(func.count())
            .select_from(TelemetryArchive)
            .where(TelemetryArchive.tenant_id == tenant_id)
        )
        or 0
    )
    rows = (
        await db.execute(
            select(TelemetryArchive, ArchiveExpiration.expired_at)
            .outerjoin(
                ArchiveExpiration,
                ArchiveExpiration.archive_id == TelemetryArchive.id,
            )
            .where(TelemetryArchive.tenant_id == tenant_id)
            .order_by(TelemetryArchive.created_at.desc(), TelemetryArchive.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return list(rows), total


def _verify_row(row: TelemetryArchive, store: ArchiveStore) -> dict[str, Any]:
    problems: list[str] = []
    try:
        actual = store.read(row.path)
    except FileNotFoundError:
        actual = None
        problems.append("archive object missing")
    except OSError:
        actual = None
        problems.append("archive object unreadable")
    except ValueError:
        actual = None
        problems.append("archive path rejected")

    if actual is None:
        actual_sha = ""
        actual_size = 0
        records: list[dict[str, Any]] = []
    else:
        actual_sha = hashlib.sha256(actual).hexdigest()
        actual_size = len(actual)
        if actual_sha != row.sha256:
            problems.append("sha256 mismatch")
        if actual_size != row.size_bytes:
            problems.append("size mismatch")
        try:
            records = _read_lines(actual)
        except (OSError, ValueError, EOFError, zlib.error):
            problems.append("unreadable archive")
            records = []

    traces = sum(1 for item in records if item["type"] == "trace")
    spans = sum(1 for item in records if item["type"] == "span")
    if traces != row.trace_count:
        problems.append("trace count mismatch")
    if spans != row.span_count:
        problems.append("span count mismatch")

    return {
        "id": row.id,
        "ok": not problems,
        "problems": problems,
        "path": row.path,
        "sha256_expected": row.sha256,
        "sha256_actual": actual_sha,
        "size_bytes_expected": row.size_bytes,
        "size_bytes_actual": actual_size,
        "trace_count_expected": row.trace_count,
        "trace_count_actual": traces,
        "span_count_expected": row.span_count,
        "span_count_actual": spans,
    }


async def verify_archive(
    db: AsyncSession, tenant_id: uuid.UUID, archive_id: uuid.UUID, store: ArchiveStore
) -> dict[str, Any]:
    """Re-read a manifest's object and compare size, checksum and counts."""
    row = await get_archive(db, tenant_id, archive_id)
    if row is None:
        raise LookupError("archive not found")
    if await expiration_for(db, tenant_id, archive_id) is not None:
        raise ArchiveExpired("archive object expired")
    return _verify_row(row, store)


async def verify_all_archives(
    db: AsyncSession,
    store: ArchiveStore,
    *,
    tenant_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Check every live archive object, continuing past individual failures.

    Intended for a scheduled bit-rot scan. Expired objects are skipped: their
    manifest is retained on purpose, but the object is gone by policy. A missing
    or damaged object is reported in `failures` instead of aborting the scan.
    """
    stmt = (
        select(TelemetryArchive)
        .outerjoin(
            ArchiveExpiration, ArchiveExpiration.archive_id == TelemetryArchive.id
        )
        .where(ArchiveExpiration.id.is_(None))
    )
    if tenant_id is not None:
        stmt = stmt.where(TelemetryArchive.tenant_id == tenant_id)
    rows = (
        (await db.execute(stmt.order_by(TelemetryArchive.created_at, TelemetryArchive.id)))
        .scalars()
        .all()
    )

    failures: list[dict[str, Any]] = []
    for row in rows:
        try:
            result = _verify_row(row, store)
        except Exception as exc:  # noqa: BLE001 - one bad object must not stop the scan
            failures.append(
                {
                    "id": str(row.id),
                    "path": row.path,
                    "problems": [f"verification error: {type(exc).__name__}"],
                }
            )
            continue
        if not result["ok"]:
            failures.append(
                {
                    "id": str(result["id"]),
                    "path": result["path"],
                    "problems": result["problems"],
                }
            )

    return {
        "checked": len(rows),
        "failed": len(failures),
        "ok": not failures,
        "failures": failures,
    }


async def expire_archives(
    db: AsyncSession,
    store: ArchiveStore,
    *,
    older_than_days: int,
    actor: Actor,
    tenant_id: uuid.UUID | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Delete archive objects past the cold-retention window.

    Each removal appends one tombstone row, so the manifest stays an immutable
    record of what was archived while the tombstone records the intentional
    removal, its actor and reason. The object is deleted before the tombstone is
    written: an interrupted run is retried safely because deleting a missing
    object is a no-op. A failed delete leaves the manifest live for the next run.
    """
    if older_than_days <= 0:
        return {"enabled": False, "reason": "ARCHIVE_RETENTION_DAYS must be > 0"}

    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=older_than_days)
    if tenant_id is not None:
        tenant_ids = [tenant_id]
    else:
        from app.models.tenancy import Tenant

        tenant_ids = list((await db.execute(select(Tenant.id))).scalars().all())

    results: dict[str, dict[str, Any]] = {}
    for current in tenant_ids:
        await set_tenant_context(db, current)
        rows = (
            (
                await db.execute(
                    select(TelemetryArchive)
                    .outerjoin(
                        ArchiveExpiration,
                        ArchiveExpiration.archive_id == TelemetryArchive.id,
                    )
                    .where(
                        TelemetryArchive.tenant_id == current,
                        TelemetryArchive.created_at < cutoff,
                        ArchiveExpiration.id.is_(None),
                    )
                    .order_by(TelemetryArchive.created_at, TelemetryArchive.id)
                )
            )
            .scalars()
            .all()
        )

        expired = 0
        failures: list[dict[str, str]] = []
        for row in rows:
            if not dry_run:
                try:
                    store.delete(row.path)
                except OSError as exc:
                    failures.append(
                        {"id": str(row.id), "error": type(exc).__name__}
                    )
                    continue
                db.add(
                    ArchiveExpiration(
                        archive_id=row.id,
                        tenant_id=current,
                        actor=actor.label,
                        reason=f"archive_retention_days={older_than_days}",
                    )
                )
            expired += 1

        if dry_run:
            await db.rollback()
        else:
            await record(
                db,
                tenant_id=current,
                actor=actor,
                action="archive.expire",
                resource_type="telemetry_archive",
                metadata={
                    "dry_run": False,
                    "expired": expired,
                    "failed": len(failures),
                    "older_than_days": older_than_days,
                },
            )
            await db.commit()
        results[str(current)] = {"expired": expired, "failed": failures}

    return {
        "enabled": True,
        "dry_run": dry_run,
        "older_than_days": older_than_days,
        "tenants": results,
    }
