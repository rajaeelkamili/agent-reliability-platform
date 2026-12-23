from __future__ import annotations

import asyncio
import os

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.engine import make_url

from app.services.dr import (
    APPEND_ONLY_TABLES,
    TENANT_TABLES,
    check_row_parity,
    verify_database,
)

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _head() -> str:
    config = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    config.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    head = ScriptDirectory.from_config(config).get_current_head()
    assert head is not None
    return head


def test_row_parity_reports_missing_and_extra_rows():
    checks = check_row_parity({"a": 2, "b": 0}, {"a": 3, "c": 1})

    status = {check.name: check.ok for check in checks}
    assert status == {"rows a": False, "rows b": False, "rows c": False}
    detail = {check.name: check.detail for check in checks}
    assert detail["rows a"] == "source=2 restored=3"
    assert detail["rows c"] == "source=None restored=1"


def test_verify_database_accepts_the_migrated_test_database():
    import asyncpg

    url = make_url(os.environ["DATABASE_URL"]).set(drivername="postgresql")

    async def run():
        conn = await asyncpg.connect(url.render_as_string(hide_password=False))
        try:
            return await verify_database(conn, head=_head())
        finally:
            await conn.close()

    report = asyncio.run(run())

    assert report.ok, report.render()
    names = {check.name for check in report.checks}
    assert "alembic revision" in names
    for table in TENANT_TABLES:
        assert f"rls {table}" in names
    for table in APPEND_ONLY_TABLES:
        assert f"append-only {table}" in names


def test_verify_database_flags_a_wrong_revision():
    import asyncpg

    url = make_url(os.environ["DATABASE_URL"]).set(drivername="postgresql")

    async def run():
        conn = await asyncpg.connect(url.render_as_string(hide_password=False))
        try:
            return await verify_database(conn, head="000000000000")
        finally:
            await conn.close()

    report = asyncio.run(run())

    assert not report.ok
    assert any("alembic revision" in check.name and not check.ok for check in report.checks)
