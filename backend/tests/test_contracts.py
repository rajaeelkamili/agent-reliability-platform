"""Response-shape contracts consumed by the console.

These tests pin the JSON keys the frontend reads. A failure here means either the
frontend must be updated in the same change, or the response model drifted by accident.
"""

from __future__ import annotations

TRACE_ENVELOPE_KEYS = {"items", "total", "limit", "offset"}
PAGE_KEYS = TRACE_ENVELOPE_KEYS
SUMMARY_KEYS = {
    "total_traces",
    "completed_traces",
    "failed_traces",
    "running_traces",
    "success_rate",
    "error_rate",
    "avg_latency_ms",
    "total_cost_usd",
    "total_tokens",
    "failure_counts",
    "model_usage",
    "latency_histogram",
}
SLO_STATUS_KEYS = {
    "slo_id",
    "name",
    "agent_name",
    "objective",
    "window_days",
    "window_start",
    "status",
    "meets_objective",
    "success_rate",
    "error_rate",
    "latency_p95_ms",
    "burn_rate",
    "breaches",
    "evidence",
}
BUDGET_STATUS_KEYS = {
    "budget_id",
    "name",
    "agent_name",
    "period",
    "period_start",
    "limit_usd",
    "spend_usd",
    "remaining_usd",
    "utilization",
    "alert_threshold",
    "hard_stop",
    "status",
}
ROUTING_DECISION_KEYS = {
    "id",
    "task",
    "constraints",
    "chosen_model_id",
    "reason",
    "estimated_cost_usd",
    "estimated_latency_ms",
    "policy_version",
    "evidence",
    "created_at",
}


def _get_page(client, path: str) -> dict:
    response = client.get(path)
    assert response.status_code == 200, (path, response.text)
    body = response.json()
    assert set(body) == PAGE_KEYS, f"{path} must return a pagination envelope"
    assert isinstance(body["items"], list)
    assert isinstance(body["total"], int)
    return body


def test_health_contract(client):
    body = client.get("/api/v1/health").json()
    assert set(body) == {"status", "version", "app"}

    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    payload = ready.json()
    assert set(payload) == {"status", "version", "checks"}
    assert payload["checks"]["database"] == "ok"


def test_traces_use_pagination_envelope(client):
    response = client.get("/api/v1/traces")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == TRACE_ENVELOPE_KEYS
    assert isinstance(body["items"], list)


def test_list_endpoints_return_pages(client):
    for path in (
        "/api/v1/models",
        "/api/v1/experiments",
        "/api/v1/benchmarks/runs",
        "/api/v1/evaluations/datasets",
        "/api/v1/evaluations/runs",
        "/api/v1/evaluations/evaluators",
        "/api/v1/failures",
        "/api/v1/costs/recommendations",
        "/api/v1/routing/decisions",
        "/api/v1/slos",
        "/api/v1/slos/status",
        "/api/v1/budgets",
        "/api/v1/budgets/status",
    ):
        _get_page(client, path)


def test_pagination_limit_and_offset_are_honoured(client):
    for prompt in ("one", "two", "three"):
        created = client.post(
            "/api/v1/evaluations/datasets", json={"name": prompt, "kind": "qa"}
        )
        assert created.status_code == 201

    first = client.get("/api/v1/evaluations/datasets", params={"limit": 2, "offset": 0})
    assert first.status_code == 200
    assert first.json()["total"] == 3
    assert len(first.json()["items"]) == 2
    assert first.json()["limit"] == 2

    second = client.get("/api/v1/evaluations/datasets", params={"limit": 2, "offset": 2})
    assert second.status_code == 200
    assert len(second.json()["items"]) == 1

    invalid = client.get("/api/v1/evaluations/datasets", params={"limit": 0})
    assert invalid.status_code == 422


def test_analytics_summary_contract(client):
    body = client.get("/api/v1/analytics/summary").json()
    assert set(body) == SUMMARY_KEYS
    assert isinstance(body["model_usage"], list)
    assert isinstance(body["latency_histogram"], list)
    assert isinstance(body["failure_counts"], dict)


def test_routing_decision_contract(client):
    created = client.post(
        "/api/v1/routing/decide",
        json={"task": "contract check", "constraints": {}},
    )
    assert created.status_code == 200, created.text
    decision = created.json()
    assert set(decision) == ROUTING_DECISION_KEYS
    assert {"candidates", "constraint_relaxation"} <= set(decision["evidence"])

    listed = _get_page(client, "/api/v1/routing/decisions")["items"]
    assert listed and set(listed[0]) == ROUTING_DECISION_KEYS


def test_slo_status_contract(client):
    created = client.post(
        "/api/v1/slos",
        json={"name": "contract-slo", "objective": 0.99, "window_days": 7},
    )
    assert created.status_code == 201, created.text

    statuses = _get_page(client, "/api/v1/slos/status")["items"]
    assert len(statuses) == 1
    assert set(statuses[0]) == SLO_STATUS_KEYS


def test_budget_status_contract(client):
    created = client.post(
        "/api/v1/budgets",
        json={"name": "contract-budget", "period": "monthly", "limit_usd": 10.0},
    )
    assert created.status_code == 201, created.text

    statuses = _get_page(client, "/api/v1/budgets/status")["items"]
    assert len(statuses) == 1
    assert set(statuses[0]) == BUDGET_STATUS_KEYS
