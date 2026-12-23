"""Cold-telemetry archive manifests.

When retention expires traces, the rows are first written to a compressed
object and described by one immutable manifest row. The manifest is
append-only (the runtime role receives SELECT/INSERT only), so a recorded
archive cannot be rewritten to hide lost data.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class TelemetryArchive(Base):
    __tablename__ = "telemetry_archives"
    __table_args__ = (
        Index("ix_telemetry_archives_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    path: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    format: Mapped[str] = mapped_column(String(32), default="ndjson.gz", nullable=False)
    cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    window_ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    trace_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    span_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ArchiveExpiration(Base):
    """Tombstone for a cold-archive object removed by policy.

    The manifest stays append-only; this row records that the object was
    intentionally expired, who requested it and why. The runtime role can
    insert and read, never update or delete.
    """

    __tablename__ = "archive_expirations"
    __table_args__ = (
        UniqueConstraint("archive_id", name="uq_archive_expirations_archive"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    archive_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("telemetry_archives.id", ondelete="CASCADE"),
        nullable=False,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    expired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    actor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


class TelemetryArchiveTrace(Base):
    """Pointer from a trace id to the archive that holds it.

    The manifest is the index of objects; this table is the index of traces, so
    retrieving one archived trace does not scan every object. Rows are written
    with the manifest and are append-only.
    """

    __tablename__ = "archive_trace_entries"
    __table_args__ = (
        Index("ix_archive_trace_entries_tenant_trace", "tenant_id", "trace_id"),
    )

    archive_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("telemetry_archives.id", ondelete="CASCADE"),
        primary_key=True,
    )
    trace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
