"""Phase 10 tenant retention overrides and legal hold

Adds one `retention_policies` row per tenant. Null overrides inherit the global
`RETENTION_*` setting, `0` keeps that table forever, and a positive value is the
tenant-specific day window. Legal hold blocks all purging until released.

Revision ID: 9c1d2e3f4a56
Revises: 7b2d9c4e1a55
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "9c1d2e3f4a56"
down_revision = "7b2d9c4e1a55"
branch_labels = None
depends_on = None

_POLICY = (
    "USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid) "
    "WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)"
)


def upgrade() -> None:
    op.create_table(
        "retention_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("trace_days", sa.Integer(), nullable=True),
        sa.Column("failure_days", sa.Integer(), nullable=True),
        sa.Column("eval_run_days", sa.Integer(), nullable=True),
        sa.Column("benchmark_run_days", sa.Integer(), nullable=True),
        sa.Column("routing_decision_days", sa.Integer(), nullable=True),
        sa.Column("ingest_batch_days", sa.Integer(), nullable=True),
        sa.Column("cost_recommendation_days", sa.Integer(), nullable=True),
        sa.Column(
            "legal_hold", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("legal_hold_reason", sa.Text(), nullable=True),
        sa.Column("legal_hold_set_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("legal_hold_set_by", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_retention_policies_tenant_id"),
        "retention_policies",
        ["tenant_id"],
        unique=True,
    )

    op.execute('ALTER TABLE "retention_policies" ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "retention_policies" FORCE ROW LEVEL SECURITY')
    op.execute(f'CREATE POLICY tenant_isolation ON "retention_policies" {_POLICY}')
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aether_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE
                    ON "retention_policies" TO aether_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute('DROP POLICY IF EXISTS tenant_isolation ON "retention_policies"')
    op.execute('ALTER TABLE "retention_policies" NO FORCE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "retention_policies" DISABLE ROW LEVEL SECURITY')
    op.drop_index(
        op.f("ix_retention_policies_tenant_id"), table_name="retention_policies"
    )
    op.drop_table("retention_policies")
