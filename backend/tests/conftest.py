from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import asyncpg
import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

BASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+asyncpg://arp:arp@localhost:5432/arp"
)
BASE = make_url(BASE_URL)
TEST_DB_NAME = os.environ.get("TEST_DB_NAME", f"{BASE.database}_test")
TEST_URL = BASE.set(database=TEST_DB_NAME)

os.environ["DATABASE_URL"] = TEST_URL.render_as_string(hide_password=False)
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("AUTH_REQUIRED", "false")
os.environ.setdefault("BOOTSTRAP_API_KEY", "test-admin-key")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
ADMIN_KEY = os.environ["BOOTSTRAP_API_KEY"]


async def _create_test_database() -> None:
    admin_url = BASE.set(drivername="postgresql", database="postgres")
    connection = await asyncpg.connect(admin_url.render_as_string(hide_password=False))
    try:
        # The runtime role exercises RLS; provisioning it before migrations lets the
        # migration grant table privileges. Local dev creates it via Compose.
        await connection.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aether_app') THEN
                    CREATE ROLE aether_app LOGIN PASSWORD 'aether_app_dev';
                END IF;
            END
            $$;
            """
        )
        exists = await connection.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB_NAME
        )
        if not exists:
            await connection.execute(f'CREATE DATABASE "{TEST_DB_NAME}"')
    finally:
        await connection.close()


@pytest.fixture(scope="session", autouse=True)
def database() -> None:
    asyncio.run(_create_test_database())
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(config, "head")


@pytest.fixture(autouse=True)
async def clean_database():
    from app.db.base import Base
    from app.db.session import SessionLocal, engine
    from app.services.bootstrap import ensure_bootstrap

    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    async with engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    async with SessionLocal() as session:
        await ensure_bootstrap(session)
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


ADMIN_KEY = "test-admin-key"


@pytest.fixture
def admin_headers() -> dict[str, str]:
    return {"X-API-Key": "test-admin-key"}


@pytest.fixture
def auth_enabled(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "auth_required", True)


@pytest.fixture
async def tenant_b() -> dict[str, str]:
    from app.core.keys import generate_api_key
    from app.db.session import SessionLocal
    from app.models.tenancy import ApiKey, Project, Tenant

    raw, prefix, digest = generate_api_key()
    async with SessionLocal() as session:
        tenant = Tenant(name="Tenant B", slug="tenant-b")
        session.add(tenant)
        await session.flush()
        project = Project(tenant_id=tenant.id, name="Project B", slug="project-b")
        session.add(project)
        await session.flush()
        session.add(
            ApiKey(
                tenant_id=tenant.id,
                project_id=project.id,
                name="tenant-b-key",
                key_prefix=prefix,
                key_hash=digest,
                scopes=["ingest", "read"],
            )
        )
        await session.commit()
    return {"X-API-Key": raw}
