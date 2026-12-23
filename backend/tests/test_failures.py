from __future__ import annotations


def test_failure_detection_is_idempotent(client):
    trace = client.post(
        "/api/v1/traces", json={"agent_name": "failing-agent", "status": "failed"}
    ).json()

    first = client.post(f"/api/v1/traces/{trace['id']}/detect-failures")
    assert first.status_code == 200
    assert first.json()["detected"] == 1

    second = client.post(f"/api/v1/traces/{trace['id']}/detect-failures")
    assert second.status_code == 200
    assert second.json()["detected"] == 0

    failures = client.get("/api/v1/failures")
    assert failures.status_code == 200
    body = failures.json()
    assert body["total"] == 1
    assert body["items"][0]["type"] == "agent_failure"
