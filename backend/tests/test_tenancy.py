from __future__ import annotations

from tests.conftest import ADMIN_KEY


def test_auth_required_rejects_missing_key(client, auth_enabled):
    assert client.get("/api/v1/traces").status_code == 401


def test_invalid_key_is_rejected(client, auth_enabled):
    response = client.get("/api/v1/traces", headers={"X-API-Key": "not-a-key"})
    assert response.status_code == 401


def test_bootstrap_key_is_accepted(client, auth_enabled):
    response = client.get("/api/v1/traces", headers={"X-API-Key": ADMIN_KEY})
    assert response.status_code == 200


def test_cross_tenant_trace_access_is_denied(client, auth_enabled, tenant_b):
    created = client.post(
        "/api/v1/traces", json={"agent_name": "tenant-b-agent"}, headers=tenant_b
    )
    assert created.status_code == 201
    trace_id = created.json()["id"]

    own = client.get(f"/api/v1/traces/{trace_id}", headers=tenant_b)
    assert own.status_code == 200

    foreign = client.get(f"/api/v1/traces/{trace_id}", headers={"X-API-Key": ADMIN_KEY})
    assert foreign.status_code == 404

    listing = client.get("/api/v1/traces", headers={"X-API-Key": ADMIN_KEY})
    assert listing.status_code == 200
    assert listing.json()["total"] == 0


def test_scope_enforcement_blocks_admin_operation(client, auth_enabled, tenant_b):
    response = client.post("/api/v1/failures/detect-all", headers=tenant_b)
    assert response.status_code == 403


def test_ingest_scope_allows_trace_creation(client, auth_enabled, tenant_b):
    response = client.post(
        "/api/v1/traces", json={"agent_name": "scoped-agent"}, headers=tenant_b
    )
    assert response.status_code == 201
