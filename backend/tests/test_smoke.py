from __future__ import annotations


def test_health(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_readiness_checks_database(client):
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json()["checks"]["database"] == "ok"


def test_create_trace_span_and_finalize(client):
    trace = client.post(
        "/api/v1/traces", json={"agent_name": "test-agent", "status": "running"}
    )
    assert trace.status_code == 201
    trace_id = trace.json()["id"]

    span = client.post(
        "/api/v1/traces/spans",
        json={
            "trace_id": trace_id,
            "name": "llm",
            "kind": "llm",
            "status": "ok",
            "tokens_input": 10,
            "tokens_output": 5,
            "cost_usd": 0.001,
        },
    )
    assert span.status_code == 201

    finalized = client.post(f"/api/v1/traces/{trace_id}/finalize")
    assert finalized.status_code == 200
    assert finalized.json()["total_tokens"] == 15

    detail = client.get(f"/api/v1/traces/{trace_id}")
    assert detail.status_code == 200
    assert len(detail.json()["spans"]) == 1

    summary = client.get("/api/v1/analytics/summary")
    assert summary.status_code == 200
    assert summary.json()["completed_traces"] == 1


def test_span_for_unknown_trace_is_404(client):
    response = client.post(
        "/api/v1/traces/spans",
        json={
            "trace_id": "00000000-0000-0000-0000-000000000000",
            "name": "orphan",
        },
    )
    assert response.status_code == 404


def test_problem_details_shape(client):
    response = client.get("/api/v1/traces/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["request_id"]


def test_model_usage_ignores_spans_without_a_model(client):
    trace = client.post("/api/v1/traces", json={"agent_name": "agent", "status": "running"}).json()
    for span in (
        {"name": "llm", "kind": "llm", "model": "gpt-4o-mini"},
        {"name": "search", "kind": "tool"},
    ):
        response = client.post("/api/v1/traces/spans", json={"trace_id": trace["id"], **span})
        assert response.status_code < 300, response.text

    usage = client.get("/api/v1/analytics/summary").json()["model_usage"]

    assert [(row["model"], row["calls"]) for row in usage] == [("gpt-4o-mini", 1)]
