"""Phase 10 telemetry archive manifests

Retention archives expired traces and spans to a compressed object before
deleting them, so cold telemetry stays retrievable without keeping it in the
hot tables. Each write produces one manifest row.

The runtime role receives SELECT and INSERT only: an archive record is proof
that data was written before deletion, so it must not be mutated afterwards.

Revision ID: c7d8e9f0a1b2
Revises: 5a7c9e2b4d61
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c7d8e9f0a1b2"
down_revision = "5a7c9e2b4d61"
branch_labels = None
depends_on = None

_POLICY = (
    "USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid) "
    "WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)"
)


def upgrade() -> None:
    op.create_table(
        "telemetry_archives",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column(
            "format", sa.String(length=32), server_default="ndjson.gz", nullable=False
        ),
        sa.Column("cutoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("window_ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trace_count", sa.Integer(), nullable=False),
        sa.Column("span_count", sa.Integer(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("path"),
    )
    op.create_index(
        op.f("ix_telemetry_archives_tenant_id"),
        "telemetry_archives",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        "ix_telemetry_archives_tenant_created",
        "telemetry_archives",
        ["tenant_id", "created_at"],
        unique=False,
    )

    op.execute('ALTER TABLE "telemetry_archives" ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "telemetry_archives" FORCE ROW LEVEL SECURITY')
    op.execute(f'CREATE POLICY tenant_isolation ON "telemetry_archives" {_POLICY}')
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aether_app') THEN
                GRANT SELECT, INSERT ON "telemetry_archives" TO aether_app;
                REVOKE UPDATE, DELETE ON "telemetry_archives" FROM aether_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute('DROP POLICY IF EXISTS tenant_isolation ON "telemetry_archives"')
    op.execute('ALTER TABLE "telemetry_archives" NO FORCE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "telemetry_archives" DISABLE ROW LEVEL SECURITY')
    op.drop_index("ix_telemetry_archives_tenant_created", table_name="telemetry_archives")
    op.drop_index(
        op.f("ix_telemetry_archives_tenant_id"), table_name="telemetry_archives"
    )
    op.drop_table("telemetry_archives")
