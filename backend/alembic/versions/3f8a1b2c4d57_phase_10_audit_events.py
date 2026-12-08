"""Phase 10 audit trail

Creates `audit_events`, an append-only control-plane history. Rows are
tenant-scoped with the same RLS policy as other domain tables. The runtime role
(`aether_app`) is granted SELECT and INSERT only, so audit history stays
immutable even if application code regresses. Default privileges from migration
`4f6a7b8c9d10` would grant UPDATE/DELETE, so those are revoked explicitly.

Revision ID: 3f8a1b2c4d57
Revises: 9c1d2e3f4a56
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "3f8a1b2c4d57"
down_revision = "9c1d2e3f4a56"
branch_labels = None
depends_on = None

_POLICY = (
    "USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid) "
    "WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)"
)


def upgrade() -> None:
    op.create_table(
        "audit_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor", sa.String(length=255), nullable=False),
        sa.Column("actor_key_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=128), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=128), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["actor_key_id"], ["api_keys.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_audit_events_tenant_id"), "audit_events", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_audit_events_action"), "audit_events", ["action"], unique=False
    )
    op.create_index(
        "ix_audit_events_tenant_created_at",
        "audit_events",
        ["tenant_id", "created_at"],
        unique=False,
    )

    op.execute('ALTER TABLE "audit_events" ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "audit_events" FORCE ROW LEVEL SECURITY')
    op.execute(f'CREATE POLICY tenant_isolation ON "audit_events" {_POLICY}')
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aether_app') THEN
                GRANT SELECT, INSERT ON "audit_events" TO aether_app;
                REVOKE UPDATE, DELETE ON "audit_events" FROM aether_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute('DROP POLICY IF EXISTS tenant_isolation ON "audit_events"')
    op.execute('ALTER TABLE "audit_events" NO FORCE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "audit_events" DISABLE ROW LEVEL SECURITY')
    op.drop_index("ix_audit_events_tenant_created_at", table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_action"), table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_tenant_id"), table_name="audit_events")
    op.drop_table("audit_events")
