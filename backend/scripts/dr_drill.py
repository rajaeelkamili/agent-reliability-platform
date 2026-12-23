"""Restore a PostgreSQL dump into a scratch database and verify it is safe.

Usage (from ``backend``)::

    python scripts/dr_drill.py                 # dump+restore+verify dev DB
    python scripts/dr_drill.py --keep          # keep the scratch database
    python scripts/dr_drill.py --verify-only postgresql://arp:arp@localhost:5433/arp

`pg_dump`/`pg_restore` are used from PATH when present; otherwise the script runs
them inside a Docker container (``--container`` or ``DR_PG_CONTAINER``, default
``aether-dev-pg``). Only the database name is changed for the scratch copy; the
host and port stay the same, so the restored database is reachable for checks.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import asyncpg
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.services.dr import table_counts, verify_database  # noqa: E402

DEFAULT_CONTAINER = "aether-dev-pg"


def alembic_head() -> str:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    head = ScriptDirectory.from_config(config).get_current_head()
    if head is None:
        raise SystemExit("could not resolve an Alembic head revision")
    return head


def _asyncpg_url(url: str) -> str:
    parsed = make_url(url)
    return parsed.set(drivername="postgresql").render_as_string(hide_password=False)


def _run(command: list[str], *, env: dict[str, str] | None = None) -> None:
    result = subprocess.run(command, capture_output=True, text=True, env=env)
    if result.returncode != 0:
        raise SystemExit(
            f"command failed ({result.returncode}): {' '.join(command)}\n"
            f"{result.stdout}\n{result.stderr}"
        )


class PgTools:
    """Runs pg_dump/pg_restore locally or through a Docker container."""

    def __init__(self, container: str | None) -> None:
        self.container = container
        self.local = shutil.which("pg_dump") is not None and container is None
        if not self.local and not container:
            self.container = os.environ.get("DR_PG_CONTAINER", DEFAULT_CONTAINER)
        if not self.local:
            self._ensure_container()

    def _ensure_container(self) -> None:
        result = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.Running}}", self.container or ""],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0 or result.stdout.strip() != "true":
            raise SystemExit(
                f"pg_dump not found on PATH and container {self.container!r} is not running; "
                "pass --container or install PostgreSQL client tools"
            )

    def _exec(self, *args: str) -> list[str]:
        if self.local:
            return list(args)
        return ["docker", "exec", self.container or "", *args]

    def dump(self, url: str, target_path: str) -> None:
        parsed = make_url(url)
        if self.local:
            env = {**os.environ, "PGPASSWORD": parsed.password or ""}
            _run(
                [
                    "pg_dump",
                    "--format=custom",
                    "--no-owner",
                    "--file",
                    target_path,
                    url,
                ],
                env=env,
            )
            return

        # Inside the container the server listens on localhost with its own DB name.
        remote_path = "/tmp/aether-drill.dump"
        env = {**os.environ}
        _run(
            [
                "docker",
                "exec",
                "-e",
                f"PGPASSWORD={parsed.password or ''}",
                self.container or "",
                "pg_dump",
                "--format=custom",
                "--no-owner",
                "-U",
                parsed.username or "postgres",
                "-d",
                parsed.database or "postgres",
                "-f",
                remote_path,
            ],
            env=env,
        )
        _run(["docker", "cp", f"{self.container}:{remote_path}", target_path])
        _run(["docker", "exec", self.container or "", "rm", "-f", remote_path])

    def create_database(self, url: str, name: str) -> None:
        parsed = make_url(url)
        self._run_db_command(parsed, ["createdb", name])

    def drop_database(self, url: str, name: str) -> None:
        parsed = make_url(url)
        self._run_db_command(parsed, ["dropdb", "--if-exists", name])

    def _run_db_command(self, parsed, args: list[str]) -> None:
        if self.local:
            _run(
                [
                    *args,
                    "-h",
                    parsed.host or "localhost",
                    "-p",
                    str(parsed.port or 5432),
                    "-U",
                    parsed.username or "postgres",
                ],
                env={**os.environ, "PGPASSWORD": parsed.password or ""},
            )
            return
        _run(
            [
                "docker",
                "exec",
                "-e",
                f"PGPASSWORD={parsed.password or ''}",
                self.container or "",
                *args,
                "-U",
                parsed.username or "postgres",
            ]
        )

    def restore(self, url: str, name: str, dump_path: str) -> None:
        parsed = make_url(url)
        if self.local:
            env = {**os.environ, "PGPASSWORD": parsed.password or ""}
            _run(
                [
                    "pg_restore",
                    "--no-owner",
                    "--exit-on-error",
                    "--dbname",
                    scratch_url(url, name),
                    dump_path,
                ],
                env=env,
            )
            return

        remote_path = "/tmp/aether-drill.dump"
        _run(["docker", "cp", dump_path, f"{self.container}:{remote_path}"])
        _run(
            [
                "docker",
                "exec",
                "-e",
                f"PGPASSWORD={parsed.password or ''}",
                self.container or "",
                "pg_restore",
                "--no-owner",
                "--exit-on-error",
                "-U",
                parsed.username or "postgres",
                "-d",
                name,
                remote_path,
            ]
        )
        _run(["docker", "exec", self.container or "", "rm", "-f", remote_path])


def scratch_url(url: str, name: str) -> str:
    return make_url(url).set(database=name).render_as_string(hide_password=False)


async def _counts(url: str) -> dict[str, int]:
    conn = await asyncpg.connect(_asyncpg_url(url))
    try:
        return await table_counts(conn)
    finally:
        await conn.close()


async def _verify(url: str, head: str, source_counts: dict[str, int] | None, role: str):
    conn = await asyncpg.connect(_asyncpg_url(url))
    try:
        return await verify_database(
            conn, head=head, source_counts=source_counts, runtime_role=role
        )
    finally:
        await conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source-url",
        default=os.environ.get(
            "DATABASE_URL", "postgresql+asyncpg://arp:arp@localhost:5432/arp"
        ),
    )
    parser.add_argument("--verify-only", metavar="URL", help="verify an existing database")
    parser.add_argument("--container", help="Docker container running PostgreSQL")
    parser.add_argument("--keep", action="store_true", help="keep the scratch database")
    parser.add_argument("--role", default="aether_app", help="runtime role to inspect")
    args = parser.parse_args()

    head = alembic_head()

    if args.verify_only:
        report = asyncio.run(_verify(args.verify_only, head, None, args.role))
        print(report.render())
        return 0 if report.ok else 1

    source = make_url(args.source_url).set(drivername="postgresql")
    source = source.render_as_string(hide_password=False)
    parsed = make_url(source)
    scratch = f"{parsed.database or 'postgres'}_dr_drill"
    tools = PgTools(args.container)

    with tempfile.TemporaryDirectory(prefix="aether-dr-") as workdir:
        dump_path = str(Path(workdir) / "aether.dump")
        print(f"dumping {parsed.database} ...")
        tools.dump(source, dump_path)
        print("collecting source row counts ...")
        source_counts = asyncio.run(_counts(source))

        print(f"restoring into {scratch} ...")
        tools.drop_database(source, scratch)
        tools.create_database(source, scratch)
        try:
            tools.restore(source, scratch, dump_path)
        except SystemExit:
            if not args.keep:
                tools.drop_database(source, scratch)
            raise

        print("verifying restored copy ...")
        report = asyncio.run(_verify(scratch_url(source, scratch), head, source_counts, args.role))
        print(report.render())

        if args.keep:
            print(f"kept scratch database {scratch!r}")
        else:
            tools.drop_database(source, scratch)
            print(f"dropped scratch database {scratch!r}")

    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
