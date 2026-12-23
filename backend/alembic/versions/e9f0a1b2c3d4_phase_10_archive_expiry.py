"""Phase 10 archive expiry tombstones

Cold archive objects are kept by default. When an operator enables
ARCHIVE_RETENTION_DAYS, the expiry job deletes the object and appends one row
here. The manifest stays append-only, so the record of what was archived can
never be rewritten; this table records the intentional removal separately.

Revision ID: e9f0a1b2c3d4
Revises: d8e9f0a1b2c3
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e9f0a1b2c3d4"
down_revision = "d8e9f0a1b2c3"
branch_labels = None
depends_on = None

_POLICY = (
    "USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid) "
    "WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)"
)


def upgrade() -> None:
    op.create_table(
        "archive_expirations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("archive_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "expired_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("actor", sa.String(length=255), nullable=True),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(
            ["archive_id"], ["telemetry_archives.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("archive_id", name="uq_archive_expirations_archive"),
    )
    op.create_index(
        op.f("ix_archive_expirations_tenant_id"),
        "archive_expirations",
        ["tenant_id"],
        unique=False,
    )

    op.execute('ALTER TABLE "archive_expirations" ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "archive_expirations" FORCE ROW LEVEL SECURITY')
    op.execute(f'CREATE POLICY tenant_isolation ON "archive_expirations" {_POLICY}')
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aether_app') THEN
                GRANT SELECT, INSERT ON "archive_expirations" TO aether_app;
                REVOKE UPDATE, DELETE ON "archive_expirations" FROM aether_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute('DROP POLICY IF EXISTS tenant_isolation ON "archive_expirations"')
    op.execute('ALTER TABLE "archive_expirations" NO FORCE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "archive_expirations" DISABLE ROW LEVEL SECURITY')
    op.drop_index(
        op.f("ix_archive_expirations_tenant_id"), table_name="archive_expirations"
    )
    op.drop_table("archive_expirations")
