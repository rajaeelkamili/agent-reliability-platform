"""Phase 10 row-level security

Tenant isolation is already enforced by application filters. This migration adds
PostgreSQL RLS as defense-in-depth on every tenant-scoped domain table.

Control-plane tables (`tenants`, `projects`, `api_keys`) stay outside RLS because
authentication must resolve a key before a tenant is known. The runtime role is
expected to be a non-owner (`DATABASE_APP_URL`); table owners and superusers
bypass RLS unless FORCE is set, and FORCE is set here so an owner that is not a
superuser is still constrained.

Revision ID: 4f6a7b8c9d10
Revises: c91317372f0b
"""

from __future__ import annotations

from alembic import op

revision = "4f6a7b8c9d10"
down_revision = "c91317372f0b"
branch_labels = None
depends_on = None

# Every table carrying tenant_id.
TENANT_TABLES = (
    "llm_models",
    "benchmark_runs",
    "benchmark_results",
    "eval_datasets",
    "eval_items",
    "evaluators",
    "evaluator_versions",
    "eval_runs",
    "eval_results",
    "failures",
    "routing_decisions",
    "ingest_batches",
    "slos",
    "budgets",
    "experiments",
    "experiment_events",
    "cost_recommendations",
    "agent_traces",
    "spans",
)

_POLICY = (
    "USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid) "
    "WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)"
)


def upgrade() -> None:
    for table in TENANT_TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f'CREATE POLICY tenant_isolation ON "{table}" {_POLICY}')

    # Grant the runtime role when it was provisioned (Compose init does this).
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aether_app') THEN
                GRANT USAGE ON SCHEMA public TO aether_app;
                GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO aether_app;
                GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO aether_app;
                ALTER DEFAULT PRIVILEGES IN SCHEMA public
                    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO aether_app;
                ALTER DEFAULT PRIVILEGES IN SCHEMA public
                    GRANT USAGE, SELECT ON SEQUENCES TO aether_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for table in reversed(TENANT_TABLES):
        op.execute(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"')
        op.execute(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY')
