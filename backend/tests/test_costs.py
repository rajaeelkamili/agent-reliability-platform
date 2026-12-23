from __future__ import annotations


def test_no_data_produces_no_recommendations(client):
    response = client.post("/api/v1/costs/recommendations/generate")
    assert response.status_code == 200
    assert response.json() == []


def test_price_counterfactual_has_evidence(client):
    trace = client.post("/api/v1/traces", json={"agent_name": "cost-agent"}).json()
    client.post(
        "/api/v1/traces/spans",
        json={
            "trace_id": trace["id"],
            "name": "llm",
            "kind": "llm",
            "model": "gpt-4o",
            "tokens_input": 100000,
            "tokens_output": 50000,
            "cost_usd": 1.0,
        },
    )
    client.post(f"/api/v1/traces/{trace['id']}/finalize")

    response = client.post("/api/v1/costs/recommendations/generate")
    assert response.status_code == 200
    recommendations = response.json()
    assert recommendations
    assert recommendations[0]["evidence"]["method"] == "price_counterfactual"
    assert recommendations[0]["estimated_savings_usd"] > 0
