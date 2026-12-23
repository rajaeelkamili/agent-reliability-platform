"""Phase 10 queued ingestion

Queued ingestion persists the validated request on the batch row so the Redis
job can carry only the batch id. `project_id` is captured at submit time because
the worker has no principal, and `attempts`/`error` record retry state.

Revision ID: 7b2d9c4e1a55
Revises: 4f6a7b8c9d10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "7b2d9c4e1a55"
down_revision = "4f6a7b8c9d10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ingest_batches",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "ingest_batches",
        sa.Column("request_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "ingest_batches",
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("ingest_batches", sa.Column("error", sa.String(length=500), nullable=True))
    op.create_foreign_key(
        "fk_ingest_batches_project",
        "ingest_batches",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_ingest_batches_tenant_status",
        "ingest_batches",
        ["tenant_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_ingest_batches_tenant_status", table_name="ingest_batches")
    op.drop_constraint("fk_ingest_batches_project", "ingest_batches", type_="foreignkey")
    op.drop_column("ingest_batches", "error")
    op.drop_column("ingest_batches", "attempts")
    op.drop_column("ingest_batches", "request_payload")
    op.drop_column("ingest_batches", "project_id")
