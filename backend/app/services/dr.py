"""Disaster-recovery verification helpers.

The drill restores a `pg_dump` into a scratch database and then proves that the
restored copy is safe to serve:

- the Alembic revision matches the current head;
- every tenant-scoped table has RLS enabled, forced, and carries the
  `tenant_isolation` policy;
- the runtime role can only append/read audit and dataset-version history;
- row counts match the source.

The functions take an ``asyncpg`` connection so they work against a restored
database without booting the application.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import asyncpg

# Tables that carry `tenant_id` and therefore must be tenant-isolated. New
# tenant tables are detected dynamically too, so a forgotten migration fails the
# drill instead of silently shipping without RLS.
TENANT_TABLES: tuple[str, ...] = (
    "llm_models",
    "benchmark_runs",
    "benchmark_results",
    "eval_datasets",
    "eval_items",
    "dataset_versions",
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
    "retention_policies",
    "audit_events",
    "telemetry_archives",
    "archive_trace_entries",
    "archive_expirations",
)

# Append-only history: the runtime role must never gain UPDATE or DELETE here.
APPEND_ONLY_TABLES: tuple[str, ...] = (
    "audit_events",
    "dataset_versions",
    "telemetry_archives",
    "archive_trace_entries",
    "archive_expirations",
)

# Control-plane tables carry `tenant_id` but stay outside RLS because
# authentication has to resolve a key before a tenant is known.
CONTROL_PLANE_TABLES: frozenset[str] = frozenset({"projects", "api_keys"})


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str
    skipped: bool = False


@dataclass
class DrillReport:
    checks: list[Check] = field(default_factory=list)

    def add(self, check: Check) -> None:
        self.checks.append(check)

    @property
    def ok(self) -> bool:
        return all(check.ok for check in self.checks if not check.skipped)

    @property
    def failures(self) -> list[Check]:
        return [check for check in self.checks if not check.ok and not check.skipped]

    def render(self) -> str:
        lines = []
        for check in self.checks:
            if check.skipped:
                status = "SKIP"
            else:
                status = "PASS" if check.ok else "FAIL"
            lines.append(f"[{status}] {check.name}: {check.detail}")
        return "\n".join(lines)


async def table_counts(conn: asyncpg.Connection) -> dict[str, int]:
    rows = await conn.fetch(
        """
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
        ORDER BY c.relname
        """
    )
    counts: dict[str, int] = {}
    for row in rows:
        table = row["relname"]
        counts[table] = int(
            await conn.fetchval(f'SELECT count(*) FROM "{table}"')  # noqa: S608 - identifiers from pg_class
        )
    return counts


async def check_alembic(conn: asyncpg.Connection, head: str) -> Check:
    current = await conn.fetchval("SELECT version_num FROM alembic_version")
    return Check(
        "alembic revision",
        current == head,
        f"restored {current or 'none'} / expected {head}",
    )


async def _tenant_tables(conn: asyncpg.Connection) -> set[str]:
    rows = await conn.fetch(
        """
        SELECT table_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND column_name = 'tenant_id'
        """
    )
    return {row["table_name"] for row in rows} - CONTROL_PLANE_TABLES


async def check_rls(conn: asyncpg.Connection) -> list[Check]:
    detected = await _tenant_tables(conn)
    expected = set(TENANT_TABLES)
    checks: list[Check] = []

    missing = sorted(detected - expected)
    checks.append(
        Check(
            "rls coverage",
            not missing,
            "all tenant tables listed" if not missing else f"unlisted: {', '.join(missing)}",
        )
    )

    for table in sorted(expected | detected):
        row = await conn.fetchrow(
            """
            SELECT c.relrowsecurity, c.relforcerowsecurity,
                   (SELECT count(*) FROM pg_policies p
                    WHERE p.schemaname = 'public' AND p.tablename = c.relname
                      AND p.policyname = 'tenant_isolation') AS policies
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relname = $1
            """,
            table,
        )
        if row is None:
            checks.append(Check(f"rls {table}", False, "table missing"))
            continue
        enabled = bool(row["relrowsecurity"]) and bool(row["relforcerowsecurity"])
        policy = int(row["policies"]) > 0
        ok = enabled and policy
        detail = (
            "enabled+forced, policy present"
            if ok
            else (
                f"enabled={row['relrowsecurity']} "
                f"forced={row['relforcerowsecurity']} policy={policy}"
            )
        )
        checks.append(Check(f"rls {table}", ok, detail))
    return checks


async def check_append_only_grants(
    conn: asyncpg.Connection, role: str = "aether_app"
) -> list[Check]:
    exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", role)
    if not exists:
        return [
            Check(
                "runtime role privileges",
                True,
                f"role {role} absent; skipped",
                skipped=True,
            )
        ]

    checks: list[Check] = []
    for table in APPEND_ONLY_TABLES:
        rows = await conn.fetch(
            """
            SELECT privilege_type
            FROM information_schema.role_table_grants
            WHERE table_schema = 'public' AND table_name = $1 AND grantee = $2
            """,
            table,
            role,
        )
        granted = {row["privilege_type"] for row in rows}
        read_write = {"SELECT", "INSERT"} <= granted
        forbidden = not ({"UPDATE", "DELETE"} & granted)
        ok = read_write and forbidden
        checks.append(
            Check(
                f"append-only {table}",
                ok,
                f"granted={sorted(granted) or 'none'}",
            )
        )
    return checks


def check_row_parity(
    source: dict[str, int], target: dict[str, int]
) -> list[Check]:
    checks: list[Check] = []
    for table in sorted(set(source) | set(target)):
        before = source.get(table)
        after = target.get(table)
        ok = before == after
        checks.append(
            Check(
                f"rows {table}",
                ok,
                f"source={before} restored={after}",
            )
        )
    return checks


async def verify_database(
    conn: asyncpg.Connection,
    *,
    head: str,
    source_counts: dict[str, int] | None = None,
    runtime_role: str = "aether_app",
) -> DrillReport:
    report = DrillReport()
    report.add(await check_alembic(conn, head))
    for check in await check_rls(conn):
        report.add(check)
    for check in await check_append_only_grants(conn, runtime_role):
        report.add(check)
    if source_counts is not None:
        restored = await table_counts(conn)
        for check in check_row_parity(source_counts, restored):
            report.add(check)
    return report
