from __future__ import annotations

import asyncio

from app.core.pagination import MAX_LIMIT


def _events(client, query: str = "") -> dict:
    response = client.get(f"/api/v1/audit{query}")
    assert response.status_code == 200, response.text
    return response.json()


def _me(client) -> dict:
    return client.get("/api/v1/auth/me").json()


def test_key_lifecycle_is_audited(client):
    me = _me(client)
    created = client.post(
        "/api/v1/auth/keys",
        json={"name": "audited-read", "scopes": ["read"], "expires_in_days": 30},
    )
    assert created.status_code == 201
    key = created.json()

    events = _events(client, "?action=api_key.created")
    assert events["total"] == 1
    event = events["items"][0]
    assert event["resource_type"] == "api_key"
    assert event["resource_id"] == key["id"]
    assert event["actor_key_id"] == me["api_key_id"]
    assert event["metadata"]["name"] == "audited-read"
    assert event["metadata"]["scopes"] == ["read"]

    rotated = client.post(f"/api/v1/auth/keys/{key['id']}/rotate")
    assert rotated.status_code == 201
    replacement = rotated.json()

    rotated_events = _events(client, f"?action=api_key.rotated&resource_id={replacement['id']}")
    assert rotated_events["total"] == 1
    rotated_event = rotated_events["items"][0]
    assert rotated_event["metadata"]["revoked_key_id"] == key["id"]

    revoked = client.delete(f"/api/v1/auth/keys/{replacement['id']}")
    assert revoked.status_code == 200
    revoked_events = _events(client, "?action=api_key.revoked")
    assert revoked_events["total"] == 1
    assert revoked_events["items"][0]["resource_id"] == replacement["id"]


def test_retention_policy_and_run_are_audited(client):
    patched = client.patch(
        "/api/v1/admin/retention",
        json={"trace_days": 45, "legal_hold": True, "legal_hold_reason": "case-42"},
    )
    assert patched.status_code == 200

    policy_events = _events(client, "?action=retention.policy_updated")
    assert policy_events["total"] == 1
    changes = policy_events["items"][0]["metadata"]["changes"]
    assert changes["trace_days"] == 45
    assert changes["legal_hold"] is True

    run = client.post("/api/v1/admin/retention/run", json={"dry_run": True})
    assert run.status_code == 200
    assert run.json()["legal_hold"] is True

    run_events = _events(client, "?action=retention.run")
    assert run_events["total"] == 1
    metadata = run_events["items"][0]["metadata"]
    assert metadata["dry_run"] is True
    assert metadata["legal_hold"] is True
    assert metadata["counts"]["traces"] == 0


def test_scheduled_job_audits_with_a_system_actor(client, monkeypatch):
    from app.config import settings as app_settings
    from app.jobs.retention import _run

    client.patch("/api/v1/admin/retention", json={"trace_days": 10})
    monkeypatch.setattr(app_settings, "retention_enabled", True)
    monkeypatch.setattr(app_settings, "retention_trace_days", 30)
    asyncio.run(_run(None, True))

    events = _events(client, "?action=retention.run")
    assert events["total"] == 1
    event = events["items"][0]
    assert event["actor"] == "system:retention-job"
    assert event["actor_key_id"] is None
    assert event["metadata"]["dry_run"] is True


def test_audit_listing_is_tenant_scoped(client, tenant_b):
    client.post("/api/v1/auth/keys", json={"name": "only-in-a", "scopes": ["read"]})
    assert _events(client, "?action=api_key.created")["total"] == 1

    other = _events_with_headers(client, tenant_b, "?action=api_key.created")
    assert other["total"] == 0
    assert other["items"] == []


def _events_with_headers(client, headers: dict[str, str], query: str = "") -> dict:
    response = client.get(f"/api/v1/audit{query}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_audit_listing_is_paginated_newest_first(client):
    for index in range(3):
        client.post(
            "/api/v1/auth/keys",
            json={"name": f"key-{index}", "scopes": ["read"]},
        )

    first = _events(client, "?action=api_key.created&limit=2")
    assert first["total"] == 3
    assert first["limit"] == 2
    assert first["offset"] == 0
    assert [item["metadata"]["name"] for item in first["items"]] == ["key-2", "key-1"]

    second = _events(client, "?action=api_key.created&limit=2&offset=2")
    assert second["total"] == 3
    assert [item["metadata"]["name"] for item in second["items"]] == ["key-0"]

    capped = client.get(f"/api/v1/audit?limit={MAX_LIMIT + 1}")
    assert capped.status_code == 422
