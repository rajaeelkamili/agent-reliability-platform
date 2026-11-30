from __future__ import annotations


def test_trace_rca_links_hypotheses_to_span_evidence(client):
    trace = client.post(
        "/api/v1/traces",
        json={"agent_name": "rca-agent", "status": "failed"},
    ).json()
    span = client.post(
        "/api/v1/traces/spans",
        json={
            "trace_id": trace["id"],
            "name": "call-model",
            "kind": "llm",
            "status": "error",
            "model": "gpt-4o",
            "latency_ms": 1200,
            "error": "provider timeout",
        },
    )
    assert span.status_code == 201

    report = client.get("/api/v1/analytics/rca", params={"trace_id": trace["id"]})
    assert report.status_code == 200
    body = report.json()
    assert body["scope"] == "trace"
    assert body["trace_id"] == trace["id"]
    categories = {hypothesis["category"] for hypothesis in body["hypotheses"]}
    assert "span_failure" in categories
    assert "latency" in categories
    assert "data_quality" in categories
    failed = next(
        hypothesis
        for hypothesis in body["hypotheses"]
        if hypothesis["category"] == "span_failure"
    )
    assert failed["confidence"] == "high"
    assert failed["evidence"]["errors"] == ["provider timeout"]
    assert "causal proof" in failed["caveat"]


def test_tenant_rca_ranks_elevated_failure_rates(client):
    for _ in range(3):
        client.post(
            "/api/v1/traces", json={"agent_name": "bad-agent", "status": "failed"}
        )
    client.post("/api/v1/traces", json={"agent_name": "good-agent", "status": "completed"})

    report = client.get("/api/v1/analytics/rca", params={"window_hours": 24})
    assert report.status_code == 200
    body = report.json()
    assert body["scope"] == "tenant"
    assert body["baseline"]["total_failed"] == 3
    assert body["baseline"]["baseline_error_rate"] == 0.75
    agent_hypotheses = [
        hypothesis
        for hypothesis in body["hypotheses"]
        if hypothesis["category"] == "agent_failure_rate"
    ]
    assert agent_hypotheses
    evidence = agent_hypotheses[0]["evidence"]
    assert evidence["agent_name"] == "bad-agent"
    assert evidence["failed"] == 3
    assert evidence["error_rate"] == 1.0
    assert "Association only" in agent_hypotheses[0]["caveat"]


def test_tenant_rca_reports_no_data_honestly(client):
    report = client.get("/api/v1/analytics/rca")
    assert report.status_code == 200
    body = report.json()
    assert body["hypotheses"][0]["category"] == "baseline"
    assert body["hypotheses"][0]["score"] == 0.0
    assert "not proof of health" in body["hypotheses"][0]["caveat"]


def test_rca_rejects_unknown_trace(client):
    report = client.get(
        "/api/v1/analytics/rca",
        params={"trace_id": "00000000-0000-0000-0000-000000000000"},
    )
    assert report.status_code == 404
