"""Phase 10 immutable dataset versions

Snapshots the dataset content when a run is created (or on demand), so an
evaluation keeps evaluating the exact items it started with even if the dataset
is edited afterwards. Version rows are tenant-scoped with RLS; the runtime role
can only SELECT and INSERT them.

Revision ID: 5a7c9e2b4d61
Revises: 3f8a1b2c4d57
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "5a7c9e2b4d61"
down_revision = "3f8a1b2c4d57"
branch_labels = None
depends_on = None

_POLICY = (
    "USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid) "
    "WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)"
)


def upgrade() -> None:
    op.create_table(
        "dataset_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["eval_datasets.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "dataset_id",
            "version",
            name="uq_dataset_versions_tenant_dataset_version",
        ),
    )
    op.create_index(
        op.f("ix_dataset_versions_tenant_id"),
        "dataset_versions",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_dataset_versions_dataset_id"),
        "dataset_versions",
        ["dataset_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_dataset_versions_content_hash"),
        "dataset_versions",
        ["content_hash"],
        unique=False,
    )

    op.add_column(
        "eval_runs",
        sa.Column(
            "dataset_version_id", postgresql.UUID(as_uuid=True), nullable=True
        ),
    )
    op.create_index(
        op.f("ix_eval_runs_dataset_version_id"),
        "eval_runs",
        ["dataset_version_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_eval_runs_dataset_version_id",
        "eval_runs",
        "dataset_versions",
        ["dataset_version_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.execute('ALTER TABLE "dataset_versions" ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "dataset_versions" FORCE ROW LEVEL SECURITY')
    op.execute(f'CREATE POLICY tenant_isolation ON "dataset_versions" {_POLICY}')
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aether_app') THEN
                GRANT SELECT, INSERT ON "dataset_versions" TO aether_app;
                REVOKE UPDATE, DELETE ON "dataset_versions" FROM aether_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_eval_runs_dataset_version_id", "eval_runs", type_="foreignkey"
    )
    op.drop_index(op.f("ix_eval_runs_dataset_version_id"), table_name="eval_runs")
    op.drop_column("eval_runs", "dataset_version_id")

    op.execute('DROP POLICY IF EXISTS tenant_isolation ON "dataset_versions"')
    op.execute('ALTER TABLE "dataset_versions" NO FORCE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "dataset_versions" DISABLE ROW LEVEL SECURITY')
    op.drop_index(
        op.f("ix_dataset_versions_content_hash"), table_name="dataset_versions"
    )
    op.drop_index(
        op.f("ix_dataset_versions_dataset_id"), table_name="dataset_versions"
    )
    op.drop_index(
        op.f("ix_dataset_versions_tenant_id"), table_name="dataset_versions"
    )
    op.drop_table("dataset_versions")
