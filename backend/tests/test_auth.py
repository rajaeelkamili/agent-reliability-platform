from __future__ import annotations

import asyncio

from sqlalchemy import select

from tests.conftest import ADMIN_KEY


async def _tenant_b_admin_key() -> dict[str, str]:
    from app.core.keys import generate_api_key
    from app.db.session import SessionLocal
    from app.models.tenancy import ApiKey, Tenant

    raw, prefix, digest = generate_api_key()
    async with SessionLocal() as session:
        tenant = (
            await session.execute(select(Tenant).where(Tenant.slug == "tenant-b"))
        ).scalar_one()
        session.add(
            ApiKey(
                tenant_id=tenant.id,
                name="tenant-b-admin",
                key_prefix=prefix,
                key_hash=digest,
                scopes=["admin"],
            )
        )
        await session.commit()
    return {"X-API-Key": raw}


def test_current_principal_reports_the_tenant(client):
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 200
    body = response.json()
    assert body["tenant_slug"] == "default"
    assert "admin" in body["scopes"]
    assert body["auth_required"] is False


def test_create_key_returns_the_secret_once(client):
    response = client.post(
        "/api/v1/auth/keys",
        json={"name": "ci-read", "scopes": ["read"], "expires_in_days": 30},
    )
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["key"].startswith(created["key_prefix"])
    assert created["status"] == "active"
    assert created["scopes"] == ["read"]

    listing = client.get("/api/v1/auth/keys").json()
    match = next(item for item in listing["items"] if item["id"] == created["id"])
    assert "key" not in match
    assert match["key_prefix"] == created["key_prefix"]


def test_created_key_authenticates_with_its_scope(client):
    created = client.post(
        "/api/v1/auth/keys", json={"name": "ingest-only", "scopes": ["ingest"]}
    ).json()
    headers = {"X-API-Key": created["key"]}

    detail = client.get("/api/v1/traces", headers=headers)
    assert detail.status_code == 403

    ingest = client.post(
        "/api/v1/ingest/traces",
        json={"traces": [{"agent_name": "scoped", "spans": []}]},
        headers={**headers, "Idempotency-Key": "scoped-1"},
    )
    assert ingest.status_code == 202


def test_revoked_key_is_rejected(client):
    created = client.post(
        "/api/v1/auth/keys", json={"name": "short-lived", "scopes": ["read"]}
    ).json()
    headers = {"X-API-Key": created["key"]}
    assert client.get("/api/v1/traces", headers=headers).status_code == 200

    revoked = client.delete(f"/api/v1/auth/keys/{created['id']}")
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
    assert client.get("/api/v1/traces", headers=headers).status_code == 401


def test_rotation_revokes_the_old_key(client):
    created = client.post(
        "/api/v1/auth/keys", json={"name": "rotating", "scopes": ["read"]}
    ).json()
    old_headers = {"X-API-Key": created["key"]}

    rotated = client.post(f"/api/v1/auth/keys/{created['id']}/rotate")
    assert rotated.status_code == 201, rotated.text
    replacement = rotated.json()
    assert replacement["key"] != created["key"]
    assert replacement["name"] == "rotating"

    assert client.get("/api/v1/traces", headers=old_headers).status_code == 401
    assert (
        client.get("/api/v1/traces", headers={"X-API-Key": replacement["key"]}).status_code
        == 200
    )

    again = client.post(f"/api/v1/auth/keys/{created['id']}/rotate")
    assert again.status_code == 409


def test_non_admin_key_cannot_manage_keys(client):
    created = client.post(
        "/api/v1/auth/keys", json={"name": "reader", "scopes": ["read"]}
    ).json()
    headers = {"X-API-Key": created["key"]}
    assert client.get("/api/v1/auth/keys", headers=headers).status_code == 403
    assert (
        client.post("/api/v1/auth/keys", json={"name": "x"}, headers=headers).status_code
        == 403
    )


def test_keys_are_tenant_scoped(client, tenant_b):
    created = client.post(
        "/api/v1/auth/keys", json={"name": "tenant-a-key", "scopes": ["read"]}
    ).json()

    assert client.get("/api/v1/auth/keys", headers=tenant_b).status_code == 403

    other_admin = asyncio.run(_tenant_b_admin_key())
    listing = client.get("/api/v1/auth/keys", headers=other_admin)
    assert listing.status_code == 200
    ids = [item["id"] for item in listing.json()["items"]]
    assert created["id"] not in ids
    assert (
        client.delete(f"/api/v1/auth/keys/{created['id']}", headers=other_admin).status_code
        == 404
    )


def test_bootstrap_static_key_still_works(client):
    response = client.get("/api/v1/auth/me", headers={"X-API-Key": ADMIN_KEY})
    assert response.status_code == 200
    body = response.json()
    assert body["tenant_slug"] == "default"
    assert "admin" in body["scopes"]
