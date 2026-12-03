from __future__ import annotations


def test_slo_status_is_computed_from_traces(client):
    client.post("/api/v1/traces", json={"agent_name": "slo-agent", "status": "completed"})
    client.post("/api/v1/traces", json={"agent_name": "slo-agent", "status": "failed"})

    created = client.post(
        "/api/v1/slos",
        json={
            "name": "slo-agent-availability",
            "agent_name": "slo-agent",
            "objective": 0.9,
            "window_days": 7,
        },
    )
    assert created.status_code == 201

    statuses = client.get("/api/v1/slos/status")
    assert statuses.status_code == 200
    body = statuses.json()["items"][0]
    assert body["status"] == "breaching"
    assert body["meets_objective"] is False
    assert body["success_rate"] == 0.5
    assert body["error_rate"] == 0.5
    assert body["evidence"]["total_traces"] == 2
    assert body["burn_rate"] > 1.0
    assert body["breaches"]


def test_slo_with_no_data_is_not_reported_as_meeting(client):
    created = client.post(
        "/api/v1/slos",
        json={"name": "empty-slo", "agent_name": "nobody", "objective": 0.99},
    )
    assert created.status_code == 201
    body = client.get("/api/v1/slos/status").json()["items"][0]
    assert body["status"] == "no_data"
    assert body["meets_objective"] is False


def test_budget_status_reports_spend_and_exceeded(client):
    client.post(
        "/api/v1/traces",
        json={"agent_name": "budget-agent", "status": "completed", "total_cost_usd": 4.0},
    )
    created = client.post(
        "/api/v1/budgets",
        json={
            "name": "budget-agent-monthly",
            "agent_name": "budget-agent",
            "period": "monthly",
            "limit_usd": 10.0,
            "alert_threshold": 0.5,
        },
    )
    assert created.status_code == 201

    status = client.get("/api/v1/budgets/status").json()["items"][0]
    assert status["spend_usd"] == 4.0
    assert status["remaining_usd"] == 6.0
    assert status["utilization"] == 0.4
    assert status["status"] == "ok"

    client.post(
        "/api/v1/traces",
        json={"agent_name": "budget-agent", "status": "completed", "total_cost_usd": 8.0},
    )
    status = client.get("/api/v1/budgets/status").json()["items"][0]
    assert status["spend_usd"] == 12.0
    assert status["status"] == "exceeded"


def test_hard_stop_budget_blocks_routing_with_evidence(client):
    client.post(
        "/api/v1/traces",
        json={"agent_name": "capped-agent", "status": "completed", "total_cost_usd": 2.0},
    )
    budget = client.post(
        "/api/v1/budgets",
        json={
            "name": "capped-agent-budget",
            "agent_name": "capped-agent",
            "period": "monthly",
            "limit_usd": 1.0,
            "hard_stop": True,
        },
    )
    assert budget.status_code == 201

    blocked = client.post(
        "/api/v1/routing/decide",
        json={"task": "summarize", "agent_name": "capped-agent", "constraints": {}},
    )
    assert blocked.status_code == 200
    body = blocked.json()
    assert body["chosen_model_id"] is None
    assert "budget" in body["reason"].lower()
    assert body["evidence"]["budget"]["status"] == "exceeded"
    assert all(not candidate["eligible"] for candidate in body["evidence"]["candidates"])

    allowed = client.post(
        "/api/v1/routing/decide",
        json={"task": "summarize", "agent_name": "other-agent", "constraints": {}},
    )
    assert allowed.json()["chosen_model_id"] is not None
