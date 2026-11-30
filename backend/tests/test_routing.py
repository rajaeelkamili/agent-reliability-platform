from __future__ import annotations


def test_routing_marks_unmeasured_quality(client):
    response = client.post(
        "/api/v1/routing/decide", json={"task": "summarize", "constraints": {}}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["policy_version"] == "routing-v1"
    assert body["chosen_model_id"] is not None
    assert body["evidence"]["constraint_relaxation"] == "none"
    sources = {candidate["quality_source"] for candidate in body["evidence"]["candidates"]}
    assert sources == {"unmeasured"}


def test_quality_floor_without_measurement_does_not_select(client):
    response = client.post(
        "/api/v1/routing/decide",
        json={"task": "critical", "constraints": {"min_quality": 0.9}},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["chosen_model_id"] is None
    assert "not relaxed" in body["reason"].lower()
    assert all(not candidate["eligible"] for candidate in body["evidence"]["candidates"])


def test_context_window_constraint_is_explained(client):
    response = client.post(
        "/api/v1/routing/decide",
        json={"task": "long-context", "constraints": {"context_tokens": 500000}},
    )
    body = response.json()
    assert response.status_code == 200
    ineligible = [
        candidate
        for candidate in body["evidence"]["candidates"]
        if "context window exceeded" in candidate["reasons"]
    ]
    assert ineligible
