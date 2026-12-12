"""Phase 10 archive trace index

Retrieving one archived trace must not scan every archive object. Each trace
written into an archive is indexed by `(archive_id, trace_id)` with the tenant
and start time, so the read path resolves an archive and then filters only that
object.

Append-only like the manifest: the runtime role can insert and select, not
update or delete.

Revision ID: d8e9f0a1b2c3
Revises: c7d8e9f0a1b2
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d8e9f0a1b2c3"
down_revision = "c7d8e9f0a1b2"
branch_labels = None
depends_on = None

_POLICY = (
    "USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid) "
    "WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)"
)


def upgrade() -> None:
    op.create_table(
        "archive_trace_entries",
        sa.Column("archive_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("trace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["archive_id"], ["telemetry_archives.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("archive_id", "trace_id"),
    )
    op.create_index(
        "ix_archive_trace_entries_tenant_trace",
        "archive_trace_entries",
        ["tenant_id", "trace_id"],
        unique=False,
    )

    op.execute('ALTER TABLE "archive_trace_entries" ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "archive_trace_entries" FORCE ROW LEVEL SECURITY')
    op.execute(f'CREATE POLICY tenant_isolation ON "archive_trace_entries" {_POLICY}')
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aether_app') THEN
                GRANT SELECT, INSERT ON "archive_trace_entries" TO aether_app;
                REVOKE UPDATE, DELETE ON "archive_trace_entries" FROM aether_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute('DROP POLICY IF EXISTS tenant_isolation ON "archive_trace_entries"')
    op.execute('ALTER TABLE "archive_trace_entries" NO FORCE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "archive_trace_entries" DISABLE ROW LEVEL SECURITY')
    op.drop_index(
        "ix_archive_trace_entries_tenant_trace", table_name="archive_trace_entries"
    )
    op.drop_table("archive_trace_entries")
